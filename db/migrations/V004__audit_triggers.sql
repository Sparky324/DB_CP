CREATE OR REPLACE FUNCTION audit.log_row_change()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, audit
AS $$
DECLARE
    v_data JSONB;
    v_record_id BIGINT;
    v_old_data JSONB;
    v_new_data JSONB;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_data := to_jsonb(OLD);
        v_old_data := v_data;
        v_new_data := NULL;
    ELSIF TG_OP = 'UPDATE' THEN
        v_data := to_jsonb(NEW);
        v_old_data := to_jsonb(OLD);
        v_new_data := to_jsonb(NEW);
    ELSE
        v_data := to_jsonb(NEW);
        v_old_data := NULL;
        v_new_data := v_data;
    END IF;

    v_record_id := (v_data ->> TG_ARGV[0])::BIGINT;

    INSERT INTO audit.audit_log (
        schema_name,
        table_name,
        record_id,
        operation,
        old_data,
        new_data,
        changed_at,
        changed_by
    )
    VALUES (
        TG_TABLE_SCHEMA,
        TG_TABLE_NAME,
        v_record_id,
        TG_OP,
        v_old_data,
        v_new_data,
        CURRENT_TIMESTAMP,
        SESSION_USER
    );

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER trg_audit_bookings
AFTER INSERT OR UPDATE OR DELETE
ON core.bookings
FOR EACH ROW
EXECUTE FUNCTION audit.log_row_change('booking_id');


CREATE TRIGGER trg_audit_tickets
AFTER INSERT OR UPDATE OR DELETE
ON core.tickets
FOR EACH ROW
EXECUTE FUNCTION audit.log_row_change('ticket_id');


CREATE TRIGGER trg_audit_payments
AFTER INSERT OR UPDATE OR DELETE
ON core.payments
FOR EACH ROW
EXECUTE FUNCTION audit.log_row_change('payment_id');


CREATE TRIGGER trg_audit_boarding_passes
AFTER INSERT OR UPDATE OR DELETE
ON core.boarding_passes
FOR EACH ROW
EXECUTE FUNCTION audit.log_row_change('boarding_pass_id');


CREATE TRIGGER trg_audit_flights
AFTER INSERT OR UPDATE OR DELETE
ON core.flights
FOR EACH ROW
EXECUTE FUNCTION audit.log_row_change('flight_id');


REVOKE ALL ON FUNCTION audit.log_row_change() FROM PUBLIC;