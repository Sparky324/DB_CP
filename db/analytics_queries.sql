-- Query: Q01 - Flight load and capacity
WITH aircraft_capacity AS (
    SELECT
        aircraft_id,
        SUM(seat_count) AS total_seats
    FROM core.cabins
    GROUP BY aircraft_id
),
flight_sales AS (
    SELECT
        t.flight_id,
        COUNT(*) AS sold_tickets,
        COUNT(DISTINCT t.booking_id) AS active_bookings
    FROM core.tickets AS t
    JOIN core.bookings AS b
        ON b.booking_id = t.booking_id
    WHERE t.status IN ('booked', 'issued', 'checked_in')
      AND b.status IN ('pending', 'confirmed', 'partially_refunded')
    GROUP BY t.flight_id
)
SELECT
    f.flight_id,
    f.flight_number,
    airline.name AS airline_name,
    departure.iata_code AS departure_airport,
    arrival.iata_code AS arrival_airport,
    f.scheduled_departure,
    capacity.total_seats,
    COALESCE(sales.sold_tickets, 0) AS sold_tickets,
    COALESCE(sales.active_bookings, 0) AS active_bookings,
    GREATEST(
        capacity.total_seats - COALESCE(sales.sold_tickets, 0),
        0
    ) AS available_seats,
    ROUND(
        100.0 * COALESCE(sales.sold_tickets, 0)
        / NULLIF(capacity.total_seats, 0),
        2
    ) AS load_percentage,
    ROW_NUMBER() OVER (
        PARTITION BY f.airline_id
        ORDER BY
            COALESCE(sales.sold_tickets, 0)::NUMERIC
                / NULLIF(capacity.total_seats, 0) DESC NULLS LAST,
            f.scheduled_departure,
            f.flight_id
    ) AS load_position_in_airline,
    SUM(COALESCE(sales.sold_tickets, 0)) OVER (
        PARTITION BY f.airline_id
        ORDER BY f.scheduled_departure, f.flight_id
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_sold_tickets
FROM core.flights AS f
JOIN core.airlines AS airline
    ON airline.airline_id = f.airline_id
JOIN core.airports AS departure
    ON departure.airport_id = f.departure_airport_id
JOIN core.airports AS arrival
    ON arrival.airport_id = f.arrival_airport_id
JOIN aircraft_capacity AS capacity
    ON capacity.aircraft_id = f.aircraft_id
LEFT OUTER JOIN flight_sales AS sales
    ON sales.flight_id = f.flight_id
WHERE f.status <> 'cancelled'
ORDER BY f.scheduled_departure, f.flight_id;

-- Query: Q02 - Route activity by airline
SELECT
    airline.airline_id,
    airline.name AS airline_name,
    departure.iata_code AS departure_airport,
    arrival.iata_code AS arrival_airport,
    COUNT(DISTINCT f.flight_id) AS flight_count,
    COUNT(DISTINCT t.ticket_id)
        FILTER (WHERE b.booking_id IS NOT NULL) AS active_ticket_count,
    COUNT(DISTINCT b.booking_id) AS active_booking_count
FROM core.flights AS f
JOIN core.airlines AS airline
    ON airline.airline_id = f.airline_id
JOIN core.airports AS departure
    ON departure.airport_id = f.departure_airport_id
JOIN core.airports AS arrival
    ON arrival.airport_id = f.arrival_airport_id
LEFT OUTER JOIN core.tickets AS t
    ON t.flight_id = f.flight_id
   AND t.status IN ('booked', 'issued', 'checked_in')
LEFT OUTER JOIN core.bookings AS b
    ON b.booking_id = t.booking_id
   AND b.status IN ('pending', 'confirmed', 'partially_refunded')
WHERE f.status <> 'cancelled'
GROUP BY
    airline.airline_id,
    airline.name,
    departure.iata_code,
    arrival.iata_code
HAVING COUNT(DISTINCT t.ticket_id)
    FILTER (WHERE b.booking_id IS NOT NULL) > 0
ORDER BY airline.name, departure.iata_code, arrival.iata_code;

-- Query: Q03 - Monthly payment and refund trends by currency
WITH monthly_cashflow AS (
    SELECT
        p.currency,
        DATE_TRUNC('month', p.created_at)::DATE AS payment_month,
        COUNT(DISTINCT p.booking_id)
            FILTER (WHERE p.payment_type = 'payment') AS paid_booking_count,
        SUM(p.amount)
            FILTER (WHERE p.payment_type = 'payment') AS gross_payments,
        SUM(p.amount)
            FILTER (WHERE p.payment_type = 'refund') AS refunds
    FROM core.payments AS p
    WHERE p.status = 'succeeded'
    GROUP BY p.currency, DATE_TRUNC('month', p.created_at)::DATE
)
SELECT
    currency,
    payment_month,
    paid_booking_count,
    COALESCE(gross_payments, 0) AS gross_payments,
    COALESCE(refunds, 0) AS refunds,
    COALESCE(gross_payments, 0) - COALESCE(refunds, 0) AS net_cashflow,
    LAG(COALESCE(gross_payments, 0) - COALESCE(refunds, 0)) OVER (
        PARTITION BY currency
        ORDER BY payment_month
    ) AS previous_month_net_cashflow,
    SUM(COALESCE(gross_payments, 0) - COALESCE(refunds, 0)) OVER (
        PARTITION BY currency
        ORDER BY payment_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_net_cashflow
FROM monthly_cashflow
ORDER BY currency, payment_month;

-- Query: Q04 - Above-average route ticket value by airline and currency
WITH route_revenue AS (
    SELECT
        airline.airline_id,
        airline.name AS airline_name,
        departure.iata_code AS departure_airport,
        arrival.iata_code AS arrival_airport,
        b.currency,
        COUNT(DISTINCT t.ticket_id) AS active_ticket_count,
        SUM(t.price) AS route_ticket_value
    FROM core.flights AS f
    JOIN core.airlines AS airline
        ON airline.airline_id = f.airline_id
    JOIN core.airports AS departure
        ON departure.airport_id = f.departure_airport_id
    JOIN core.airports AS arrival
        ON arrival.airport_id = f.arrival_airport_id
    JOIN core.tickets AS t
        ON t.flight_id = f.flight_id
    JOIN core.bookings AS b
        ON b.booking_id = t.booking_id
    WHERE f.status <> 'cancelled'
      AND t.status IN ('booked', 'issued', 'checked_in')
      AND b.status IN ('pending', 'confirmed', 'partially_refunded')
    GROUP BY
        airline.airline_id,
        airline.name,
        departure.iata_code,
        arrival.iata_code,
        b.currency
    HAVING COUNT(DISTINCT t.ticket_id) >= 2
),
ranked_routes AS (
    SELECT
        route_revenue.*,
        RANK() OVER (
            PARTITION BY airline_id, currency
            ORDER BY route_ticket_value DESC
        ) AS revenue_rank
    FROM route_revenue
)
SELECT
    route.airline_id,
    route.airline_name,
    route.departure_airport,
    route.arrival_airport,
    route.currency,
    route.active_ticket_count,
    route.route_ticket_value,
    route.revenue_rank
FROM ranked_routes AS route
WHERE route.route_ticket_value >= (
    SELECT AVG(comparison.route_ticket_value)
    FROM route_revenue AS comparison
    WHERE comparison.airline_id = route.airline_id
      AND comparison.currency = route.currency
)
ORDER BY route.airline_name, route.currency, route.revenue_rank;

-- Query: Q05 - Monthly booking activity and running totals
WITH monthly_bookings AS (
    SELECT
        DATE_TRUNC('month', b.created_at)::DATE AS booking_month,
        b.status AS booking_status,
        b.currency,
        COUNT(*) AS booking_count,
        SUM(b.total_amount) AS booked_amount,
        AVG(b.total_amount) AS average_booking_amount
    FROM core.bookings AS b
    GROUP BY
        DATE_TRUNC('month', b.created_at)::DATE,
        b.status,
        b.currency
)
SELECT
    booking_month,
    booking_status,
    currency,
    booking_count,
    booked_amount,
    average_booking_amount,
    LAG(booking_count) OVER (
        PARTITION BY booking_status, currency
        ORDER BY booking_month
    ) AS previous_month_booking_count,
    SUM(booking_count) OVER (
        PARTITION BY booking_status, currency
        ORDER BY booking_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_booking_count
FROM monthly_bookings
ORDER BY currency, booking_status, booking_month;

-- Query: Q06 - Flights without active ticket bookings
SELECT
    f.flight_id,
    f.flight_number,
    airline.name AS airline_name,
    departure.iata_code AS departure_airport,
    arrival.iata_code AS arrival_airport,
    f.scheduled_departure,
    f.status AS flight_status
FROM core.flights AS f
JOIN core.airlines AS airline
    ON airline.airline_id = f.airline_id
JOIN core.airports AS departure
    ON departure.airport_id = f.departure_airport_id
JOIN core.airports AS arrival
    ON arrival.airport_id = f.arrival_airport_id
WHERE f.status <> 'cancelled'
  AND NOT EXISTS (
      SELECT 1
      FROM core.tickets AS t
      JOIN core.bookings AS b
          ON b.booking_id = t.booking_id
      WHERE t.flight_id = f.flight_id
        AND t.status IN ('booked', 'issued', 'checked_in')
        AND b.status IN ('pending', 'confirmed', 'partially_refunded')
  )
ORDER BY f.scheduled_departure, f.flight_id;

-- Query: Q07 - Customers with repeat completed bookings
WITH ticketed_bookings AS (
    SELECT
        b.booking_id,
        b.user_id,
        b.created_at,
        b.total_amount,
        b.currency
    FROM core.bookings AS b
    WHERE b.status IN ('confirmed', 'partially_refunded')
      AND EXISTS (
          SELECT 1
          FROM core.tickets AS t
          WHERE t.booking_id = b.booking_id
            AND t.status IN ('issued', 'checked_in')
      )
)
SELECT
    u.user_id,
    u.full_name,
    COUNT(tb.booking_id) AS completed_booking_count,
    SUM(tb.total_amount) AS booking_amount,
    tb.currency
FROM core.users AS u
LEFT OUTER JOIN ticketed_bookings AS tb
    ON tb.user_id = u.user_id
GROUP BY u.user_id, u.full_name, tb.currency
HAVING COUNT(tb.booking_id) > 1
ORDER BY completed_booking_count DESC, u.user_id, tb.currency;

-- Query: Q08 - Fare-class sales mix by flight
SELECT
    f.flight_id,
    f.flight_number,
    airline.name AS airline_name,
    fare.fare_code,
    fare.fare_name,
    b.currency,
    COUNT(DISTINCT t.ticket_id)
        FILTER (WHERE b.booking_id IS NOT NULL) AS active_ticket_count,
    COUNT(DISTINCT b.booking_id) AS active_booking_count,
    SUM(t.price) FILTER (WHERE b.booking_id IS NOT NULL) AS active_ticket_value
FROM core.flights AS f
JOIN core.airlines AS airline
    ON airline.airline_id = f.airline_id
JOIN core.fare_classes AS fare
    ON fare.flight_id = f.flight_id
LEFT OUTER JOIN core.tickets AS t
    ON t.flight_id = f.flight_id
   AND t.fare_class_id = fare.fare_class_id
   AND t.status IN ('booked', 'issued', 'checked_in')
LEFT OUTER JOIN core.bookings AS b
    ON b.booking_id = t.booking_id
   AND b.status IN ('pending', 'confirmed', 'partially_refunded')
WHERE f.status <> 'cancelled'
GROUP BY
    f.flight_id,
    f.flight_number,
    airline.name,
    fare.fare_code,
    fare.fare_name,
    b.currency
HAVING COUNT(DISTINCT t.ticket_id)
    FILTER (WHERE b.booking_id IS NOT NULL) > 0
ORDER BY airline.name, f.scheduled_departure, fare.fare_code, b.currency;

-- Report: R01 - Flight occupancy and airline efficiency
WITH aircraft_capacity AS (
    SELECT
        aircraft_id,
        SUM(seat_count) AS total_seats
    FROM core.cabins
    GROUP BY aircraft_id
),
flight_activity AS (
    SELECT
        t.flight_id,
        COUNT(*) AS active_ticket_count,
        COUNT(DISTINCT t.booking_id) AS active_booking_count
    FROM core.tickets AS t
    JOIN core.bookings AS b
        ON b.booking_id = t.booking_id
    WHERE t.status IN ('booked', 'issued', 'checked_in')
      AND b.status IN ('pending', 'confirmed', 'partially_refunded')
    GROUP BY t.flight_id
),
flight_metrics AS (
    SELECT
        f.flight_id,
        f.flight_number,
        f.airline_id,
        airline.name AS airline_name,
        departure.iata_code AS departure_airport,
        arrival.iata_code AS arrival_airport,
        f.scheduled_departure,
        capacity.total_seats,
        COALESCE(activity.active_ticket_count, 0) AS active_ticket_count,
        COALESCE(activity.active_booking_count, 0) AS active_booking_count,
        ROUND(
            100.0 * COALESCE(activity.active_ticket_count, 0)
            / NULLIF(capacity.total_seats, 0),
            2
        ) AS load_percentage
    FROM core.flights AS f
    JOIN core.airlines AS airline
        ON airline.airline_id = f.airline_id
    JOIN core.airports AS departure
        ON departure.airport_id = f.departure_airport_id
    JOIN core.airports AS arrival
        ON arrival.airport_id = f.arrival_airport_id
    JOIN aircraft_capacity AS capacity
        ON capacity.aircraft_id = f.aircraft_id
    LEFT OUTER JOIN flight_activity AS activity
        ON activity.flight_id = f.flight_id
    WHERE f.status <> 'cancelled'
),
ranked_flights AS (
    SELECT
        flight_metrics.*,
        RANK() OVER (
            PARTITION BY airline_id
            ORDER BY load_percentage DESC
        ) AS airline_load_rank,
        AVG(load_percentage) OVER (
            PARTITION BY airline_id
        ) AS airline_average_load,
        SUM(active_ticket_count) OVER (
            PARTITION BY airline_id
            ORDER BY scheduled_departure, flight_id
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_airline_tickets
    FROM flight_metrics
)
SELECT
    flight_id,
    flight_number,
    airline_id,
    airline_name,
    departure_airport,
    arrival_airport,
    scheduled_departure,
    total_seats,
    active_ticket_count,
    active_booking_count,
    load_percentage,
    airline_load_rank,
    ROUND(airline_average_load, 2) AS airline_average_load,
    cumulative_airline_tickets
FROM ranked_flights
ORDER BY airline_name, airline_load_rank, scheduled_departure, flight_id;

-- Report: R02 - Airline financial performance by month and currency
WITH booking_airline_value AS (
    SELECT
        b.booking_id,
        f.airline_id,
        SUM(t.price) AS airline_ticket_value
    FROM core.bookings AS b
    JOIN core.tickets AS t
        ON t.booking_id = b.booking_id
    JOIN core.flights AS f
        ON f.flight_id = t.flight_id
    GROUP BY b.booking_id, f.airline_id
),
booking_allocation AS (
    SELECT
        booking_id,
        airline_id,
        airline_ticket_value
            / NULLIF(
                SUM(airline_ticket_value) OVER (PARTITION BY booking_id),
                0
            ) AS allocation_share
    FROM booking_airline_value
),
allocated_transactions AS (
    SELECT
        allocation.airline_id,
        payment.currency,
        DATE_TRUNC('month', payment.created_at)::DATE AS payment_month,
        payment.booking_id,
        payment.payment_type,
        payment.amount * allocation.allocation_share AS allocated_amount
    FROM core.payments AS payment
    JOIN booking_allocation AS allocation
        ON allocation.booking_id = payment.booking_id
    WHERE payment.status = 'succeeded'
      AND payment.payment_type IN ('payment', 'refund')
),
monthly_totals AS (
    SELECT
        airline_id,
        currency,
        payment_month,
        COUNT(DISTINCT booking_id)
            FILTER (WHERE payment_type = 'payment') AS paid_booking_count,
        COUNT(DISTINCT booking_id)
            FILTER (WHERE payment_type = 'refund') AS refunded_booking_count,
        SUM(allocated_amount)
            FILTER (WHERE payment_type = 'payment') AS gross_payments,
        SUM(allocated_amount)
            FILTER (WHERE payment_type = 'refund') AS refunds
    FROM allocated_transactions
    GROUP BY airline_id, currency, payment_month
),
monthly_bounds AS (
    SELECT
        airline_id,
        currency,
        MIN(payment_month) AS first_month,
        MAX(payment_month) AS last_month
    FROM monthly_totals
    GROUP BY airline_id, currency
),
month_calendar AS (
    SELECT
        bounds.airline_id,
        bounds.currency,
        generated_month.month_start::DATE AS payment_month
    FROM monthly_bounds AS bounds
    CROSS JOIN LATERAL GENERATE_SERIES(
        bounds.first_month::TIMESTAMP,
        bounds.last_month::TIMESTAMP,
        INTERVAL '1 month'
    ) AS generated_month(month_start)
),
dense_monthly_totals AS (
    SELECT
        calendar.airline_id,
        airline.name AS airline_name,
        calendar.currency,
        calendar.payment_month,
        COALESCE(totals.paid_booking_count, 0) AS paid_booking_count,
        COALESCE(totals.refunded_booking_count, 0) AS refunded_booking_count,
        COALESCE(totals.gross_payments, 0) AS gross_payments,
        COALESCE(totals.refunds, 0) AS refunds,
        COALESCE(totals.gross_payments, 0)
            - COALESCE(totals.refunds, 0) AS net_revenue
    FROM month_calendar AS calendar
    JOIN core.airlines AS airline
        ON airline.airline_id = calendar.airline_id
    LEFT OUTER JOIN monthly_totals AS totals
        ON totals.airline_id = calendar.airline_id
       AND totals.currency = calendar.currency
       AND totals.payment_month = calendar.payment_month
)
SELECT
    airline_id,
    airline_name,
    currency,
    payment_month,
    paid_booking_count,
    refunded_booking_count,
    gross_payments,
    refunds,
    net_revenue,
    LAG(net_revenue) OVER (
        PARTITION BY airline_id, currency
        ORDER BY payment_month
    ) AS previous_month_net_revenue,
    SUM(net_revenue) OVER (
        PARTITION BY airline_id, currency
        ORDER BY payment_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_net_revenue
FROM dense_monthly_totals
ORDER BY airline_name, currency, payment_month;
