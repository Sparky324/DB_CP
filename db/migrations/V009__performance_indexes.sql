BEGIN;

CREATE INDEX IF NOT EXISTS idx_tickets_fare_class_status
    ON core.tickets (fare_class_id, status);

CREATE INDEX IF NOT EXISTS idx_tickets_flight_status
    ON core.tickets (flight_id, status);

CREATE INDEX IF NOT EXISTS idx_bookings_status_created
    ON core.bookings (status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_payments_booking_status
    ON core.payments (booking_id, status);

DROP INDEX IF EXISTS core.idx_tickets_fare_class;
DROP INDEX IF EXISTS core.idx_payments_booking;

COMMIT;
