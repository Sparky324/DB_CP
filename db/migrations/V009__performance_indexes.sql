-- V009: performance indexes for the characteristic workload queries.
--
-- Justification (see docs/performance.md and scripts/performance.py):
--
-- idx_tickets_fare_class_status
--   Hot path of the booking flow: the quota check counts active tickets
--   per fare class (core.tickets WHERE fare_class_id = ? AND status IN
--   (...)); the same predicate is used by core.v_flight_availability.
--   The existing idx_tickets_fare_class (fare_class_id) alone forces a
--   heap filter on status for every matched row.
--
-- idx_tickets_flight_status
--   Seat-availability and check-in flows resolve tickets by flight:
--   core.v_flight_availability, the Q06 "flights without active sales"
--   analytics query (NOT EXISTS on t.flight_id) and seat-map lookups.
--   core.tickets had no index on flight_id at all, so every such probe
--   scanned the whole table.
--
-- idx_bookings_status_created
--   Administrative listing of recent bookings filtered by status with
--   ORDER BY created_at DESC and LIMIT: the index provides the ordering
--   directly and allows early termination.
--
-- idx_payments_booking_status
--   The confirmation flow sums succeeded payments per booking
--   (core.confirm_booking, pay_booking, materialized view rebuilds);
--   the composite index serves booking_id + status without heap filters.
--
-- The redundant single-column indexes below are dropped: their key is a
-- strict prefix of the new composite indexes, so they only added write
-- overhead without serving any query that the composites cannot serve.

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
