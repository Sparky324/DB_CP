CREATE OR REPLACE VIEW core.v_flight_load AS
WITH aircraft_capacity AS (
    SELECT
        aircraft_id,
        SUM(seat_count) AS total_seats
    FROM core.cabins
    GROUP BY aircraft_id
),
flight_tickets AS (
    SELECT
        flight_id,
        COUNT(*) AS occupied_seats
    FROM core.tickets
    WHERE status IN ('booked', 'issued', 'checked_in')
    GROUP BY flight_id
)
SELECT
    f.flight_id,
    f.flight_number,
    a.name AS airline_name,
    dep.iata_code AS departure_airport,
    arr.iata_code AS arrival_airport,
    f.scheduled_departure,
    f.status AS flight_status,
    COALESCE(ac.total_seats, 0) AS total_seats,
    COALESCE(ft.occupied_seats, 0) AS occupied_seats,
    GREATEST(
        COALESCE(ac.total_seats, 0) - COALESCE(ft.occupied_seats, 0),
        0
    ) AS available_seats,
    CASE
        WHEN COALESCE(ac.total_seats, 0) = 0 THEN 0
        ELSE ROUND(
            COALESCE(ft.occupied_seats, 0)::NUMERIC
            / ac.total_seats * 100,
            2
        )
    END AS load_percentage
FROM core.flights f
JOIN core.airlines a
    ON a.airline_id = f.airline_id
JOIN core.airports dep
    ON dep.airport_id = f.departure_airport_id
JOIN core.airports arr
    ON arr.airport_id = f.arrival_airport_id
LEFT JOIN aircraft_capacity ac
    ON ac.aircraft_id = f.aircraft_id
LEFT JOIN flight_tickets ft
    ON ft.flight_id = f.flight_id;


CREATE OR REPLACE VIEW core.v_route_popularity AS
SELECT
    dep.airport_id AS departure_airport_id,
    dep.iata_code AS departure_airport,
    dep.city AS departure_city,
    arr.airport_id AS arrival_airport_id,
    arr.iata_code AS arrival_airport,
    arr.city AS arrival_city,
    COUNT(DISTINCT f.flight_id) AS flight_count,
    COUNT(t.ticket_id) AS sold_tickets
FROM core.flights f
JOIN core.airports dep
    ON dep.airport_id = f.departure_airport_id
JOIN core.airports arr
    ON arr.airport_id = f.arrival_airport_id
LEFT JOIN core.tickets t
    ON t.flight_id = f.flight_id
   AND t.status IN ('booked', 'issued', 'checked_in')
WHERE f.status <> 'cancelled'
GROUP BY
    dep.airport_id,
    dep.iata_code,
    dep.city,
    arr.airport_id,
    arr.iata_code,
    arr.city;


CREATE OR REPLACE VIEW core.v_airline_revenue AS
SELECT
    a.airline_id,
    a.name AS airline_name,
    b.currency,
    COUNT(t.ticket_id) AS sold_tickets,
    COALESCE(SUM(t.price), 0) AS ticket_revenue
FROM core.airlines a
JOIN core.flights f
    ON f.airline_id = a.airline_id
JOIN core.tickets t
    ON t.flight_id = f.flight_id
JOIN core.bookings b
    ON b.booking_id = t.booking_id
WHERE t.status IN ('booked', 'issued', 'checked_in')
GROUP BY
    a.airline_id,
    a.name,
    b.currency;


CREATE OR REPLACE VIEW core.v_booking_statistics AS
SELECT
    DATE_TRUNC('day', created_at)::DATE AS booking_date,
    status,
    currency,
    COUNT(*) AS booking_count,
    SUM(total_amount) AS total_booking_amount,
    AVG(total_amount) AS average_booking_amount
FROM core.bookings
GROUP BY
    DATE_TRUNC('day', created_at)::DATE,
    status,
    currency;


GRANT SELECT ON core.v_flight_load TO app_user;
GRANT SELECT ON core.v_route_popularity TO app_user;
GRANT SELECT ON core.v_airline_revenue TO app_user;
GRANT SELECT ON core.v_booking_statistics TO app_user;