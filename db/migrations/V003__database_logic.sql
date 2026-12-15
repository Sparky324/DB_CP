CREATE OR REPLACE FUNCTION core.confirm_booking(p_booking_id BIGINT)
RETURNS core.bookings
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking core.bookings%ROWTYPE;
    v_ticket_count BIGINT;
    v_paid_amount NUMERIC(12, 2);
BEGIN
    SELECT *
    INTO v_booking
    FROM core.bookings
    WHERE booking_id = p_booking_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Booking % does not exist', p_booking_id;
    END IF;

    IF v_booking.status <> 'pending' THEN
        RAISE EXCEPTION 'Booking % is not pending', p_booking_id;
    END IF;

    IF v_booking.expires_at IS NOT NULL
       AND v_booking.expires_at <= CURRENT_TIMESTAMP THEN
        RAISE EXCEPTION 'Booking % has expired', p_booking_id;
    END IF;

    SELECT COUNT(*)
    INTO v_ticket_count
    FROM core.tickets
    WHERE booking_id = p_booking_id
      AND status NOT IN ('cancelled', 'refunded');

    IF v_ticket_count = 0 THEN
        RAISE EXCEPTION 'Booking % has no active tickets', p_booking_id;
    END IF;

    SELECT COALESCE(
        SUM(
            CASE
                WHEN payment_type = 'payment' THEN amount
                WHEN payment_type = 'refund' THEN -amount
                ELSE 0
            END
        ),
        0
    )
    INTO v_paid_amount
    FROM core.payments
    WHERE booking_id = p_booking_id
      AND status = 'succeeded';

    IF v_paid_amount < v_booking.total_amount THEN
        RAISE EXCEPTION 'Booking % is not fully paid', p_booking_id;
    END IF;

    UPDATE core.bookings
    SET status = 'confirmed'
    WHERE booking_id = p_booking_id
    RETURNING * INTO v_booking;

    UPDATE core.tickets
    SET status = 'issued',
        issued_at = COALESCE(issued_at, CURRENT_TIMESTAMP)
    WHERE booking_id = p_booking_id
      AND status = 'booked';

    RETURN v_booking;
END;
$$;


CREATE OR REPLACE FUNCTION core.cancel_booking(p_booking_id BIGINT)
RETURNS core.bookings
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking core.bookings%ROWTYPE;
BEGIN
    SELECT *
    INTO v_booking
    FROM core.bookings
    WHERE booking_id = p_booking_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Booking % does not exist', p_booking_id;
    END IF;

    IF v_booking.status NOT IN ('pending', 'confirmed') THEN
        RAISE EXCEPTION 'Booking % cannot be cancelled from status %',
            p_booking_id, v_booking.status;
    END IF;

    UPDATE core.tickets
    SET status = 'cancelled'
    WHERE booking_id = p_booking_id
      AND status IN ('booked', 'issued', 'checked_in');

    UPDATE core.boarding_passes bp
    SET status = 'cancelled'
    FROM core.tickets t
    WHERE bp.ticket_id = t.ticket_id
      AND t.booking_id = p_booking_id
      AND bp.status = 'issued';

    UPDATE core.bookings
    SET status = 'cancelled'
    WHERE booking_id = p_booking_id
    RETURNING * INTO v_booking;

    RETURN v_booking;
END;
$$;


CREATE OR REPLACE FUNCTION core.check_ticket_availability()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking_status VARCHAR(30);
    v_quota INTEGER;
    v_reserved BIGINT;
    v_exclude_ticket_id BIGINT;
BEGIN
    IF NEW.status NOT IN ('booked', 'issued', 'checked_in') THEN
        RETURN NEW;
    END IF;

    SELECT status
    INTO v_booking_status
    FROM core.bookings
    WHERE booking_id = NEW.booking_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Booking % does not exist', NEW.booking_id;
    END IF;

    IF TG_OP = 'INSERT' AND v_booking_status <> 'pending' THEN
        RAISE EXCEPTION 'New tickets can only be added to pending bookings';
    END IF;

    IF TG_OP = 'UPDATE'
       AND v_booking_status NOT IN ('pending', 'confirmed') THEN
        RAISE EXCEPTION 'Tickets cannot be activated for this booking';
    END IF;

    SELECT quota
    INTO v_quota
    FROM core.fare_classes
    WHERE fare_class_id = NEW.fare_class_id
      AND flight_id = NEW.flight_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Fare class does not belong to flight %', NEW.flight_id;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        v_exclude_ticket_id := OLD.ticket_id;
    END IF;

    SELECT COUNT(*)
    INTO v_reserved
    FROM core.tickets
    WHERE fare_class_id = NEW.fare_class_id
      AND flight_id = NEW.flight_id
      AND status IN ('booked', 'issued', 'checked_in')
      AND (
          v_exclude_ticket_id IS NULL
          OR ticket_id <> v_exclude_ticket_id
      );

    IF v_reserved >= v_quota THEN
        RAISE EXCEPTION 'No available seats in fare class %', NEW.fare_class_id;
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_check_ticket_availability
BEFORE INSERT OR UPDATE OF booking_id, fare_class_id, flight_id, status
ON core.tickets
FOR EACH ROW
EXECUTE FUNCTION core.check_ticket_availability();


CREATE OR REPLACE FUNCTION core.update_booking_total()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking_id BIGINT;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_booking_id := OLD.booking_id;
    ELSE
        v_booking_id := NEW.booking_id;
    END IF;

    UPDATE core.bookings
    SET total_amount = COALESCE(
        (
            SELECT SUM(price)
            FROM core.tickets
            WHERE booking_id = v_booking_id
              AND status NOT IN ('cancelled', 'refunded')
        ),
        0
    )
    WHERE booking_id = v_booking_id;

    IF TG_OP = 'UPDATE' AND OLD.booking_id <> NEW.booking_id THEN
        UPDATE core.bookings
        SET total_amount = COALESCE(
            (
                SELECT SUM(price)
                FROM core.tickets
                WHERE booking_id = OLD.booking_id
                  AND status NOT IN ('cancelled', 'refunded')
            ),
            0
        )
        WHERE booking_id = OLD.booking_id;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_update_booking_total
AFTER INSERT OR UPDATE OF booking_id, price, status OR DELETE
ON core.tickets
FOR EACH ROW
EXECUTE FUNCTION core.update_booking_total();


CREATE OR REPLACE VIEW core.v_booking_details AS
SELECT
    b.booking_id,
    b.booking_reference,
    b.status,
    b.created_at,
    b.expires_at,
    b.total_amount,
    b.currency,
    u.user_id,
    u.email,
    u.full_name,
    COALESCE(t.ticket_count, 0) AS ticket_count,
    COALESCE(p.paid_amount, 0) AS paid_amount
FROM core.bookings b
JOIN core.users u
    ON u.user_id = b.user_id
LEFT JOIN LATERAL (
    SELECT COUNT(*) AS ticket_count
    FROM core.tickets
    WHERE booking_id = b.booking_id
      AND status NOT IN ('cancelled', 'refunded')
) t ON TRUE
LEFT JOIN LATERAL (
    SELECT SUM(
        CASE
            WHEN payment_type = 'payment' THEN amount
            WHEN payment_type = 'refund' THEN -amount
            ELSE 0
        END
    ) AS paid_amount
    FROM core.payments
    WHERE booking_id = b.booking_id
      AND status = 'succeeded'
) p ON TRUE;


CREATE OR REPLACE VIEW core.v_flight_availability AS
SELECT
    f.flight_id,
    f.flight_number,
    f.scheduled_departure,
    f.scheduled_arrival,
    fc.fare_class_id,
    fc.fare_code,
    fc.fare_name,
    fc.price,
    fc.quota,
    COUNT(t.ticket_id) AS reserved_seats,
    GREATEST(
        fc.quota - COUNT(t.ticket_id),
        0
    ) AS available_seats
FROM core.flights f
JOIN core.fare_classes fc
    ON fc.flight_id = f.flight_id
LEFT JOIN core.tickets t
    ON t.fare_class_id = fc.fare_class_id
   AND t.flight_id = f.flight_id
   AND t.status IN ('booked', 'issued', 'checked_in')
WHERE f.status <> 'cancelled'
GROUP BY
    f.flight_id,
    f.flight_number,
    f.scheduled_departure,
    f.scheduled_arrival,
    fc.fare_class_id,
    fc.fare_code,
    fc.fare_name,
    fc.price,
    fc.quota;


GRANT EXECUTE ON FUNCTION core.confirm_booking(BIGINT) TO app_user;
GRANT EXECUTE ON FUNCTION core.cancel_booking(BIGINT) TO app_user;
GRANT SELECT ON core.v_booking_details TO app_user;
GRANT SELECT ON core.v_flight_availability TO app_user;