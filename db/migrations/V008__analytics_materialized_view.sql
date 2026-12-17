BEGIN;

CREATE MATERIALIZED VIEW core.mv_airline_monthly_financials AS
WITH booking_airline_values AS (
    SELECT
        t.booking_id,
        f.airline_id,
        SUM(t.price) AS airline_ticket_value
    FROM core.tickets AS t
    JOIN core.flights AS f
        ON f.flight_id = t.flight_id
    GROUP BY t.booking_id, f.airline_id
),
booking_airline_shares AS (
    SELECT
        booking_id,
        airline_id,
        airline_ticket_value
            / NULLIF(
                SUM(airline_ticket_value) OVER (PARTITION BY booking_id),
                0
            ) AS allocation_share
    FROM booking_airline_values
),
payment_parts AS (
    SELECT
        payment.payment_id,
        payment.booking_id,
        share.airline_id,
        payment.payment_type,
        payment.currency,
        payment.amount,
        COALESCE(payment.completed_at, payment.created_at) AS transaction_at,
        payment.amount * share.allocation_share AS proportional_amount,
        ROW_NUMBER() OVER (
            PARTITION BY payment.payment_id
            ORDER BY share.airline_id
        ) AS carrier_number,
        COUNT(*) OVER (
            PARTITION BY payment.payment_id
        ) AS carrier_count,
        SUM(payment.amount * share.allocation_share) OVER (
            PARTITION BY payment.payment_id
            ORDER BY share.airline_id
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) AS earlier_allocations
    FROM core.payments AS payment
    JOIN booking_airline_shares AS share
        ON share.booking_id = payment.booking_id
    WHERE payment.status = 'succeeded'
      AND payment.payment_type IN ('payment', 'refund')
),
allocated_transactions AS (
    SELECT
        payment_parts.booking_id,
        payment_parts.airline_id,
        payment_parts.currency,
        DATE_TRUNC('month', payment_parts.transaction_at)::DATE
            AS reporting_month,
        payment_parts.payment_type,
        payment_parts.transaction_at,
        CASE
            WHEN payment_parts.carrier_number = payment_parts.carrier_count
                THEN payment_parts.amount
                    - COALESCE(payment_parts.earlier_allocations, 0::NUMERIC)
            ELSE payment_parts.proportional_amount
        END AS allocated_amount
    FROM payment_parts
)
SELECT
    airline.airline_id,
    airline.name AS airline_name,
    transactions.reporting_month,
    transactions.currency,
    COUNT(DISTINCT transactions.booking_id) AS booking_count,
    COUNT(DISTINCT transactions.booking_id)
        FILTER (WHERE transactions.payment_type = 'payment')
        AS paid_booking_count,
    COALESCE(
        SUM(transactions.allocated_amount)
            FILTER (WHERE transactions.payment_type = 'payment'),
        0::NUMERIC
    ) AS gross_payments,
    COALESCE(
        SUM(transactions.allocated_amount)
            FILTER (WHERE transactions.payment_type = 'refund'),
        0::NUMERIC
    ) AS refunds,
    COALESCE(
        SUM(transactions.allocated_amount)
            FILTER (WHERE transactions.payment_type = 'payment'),
        0::NUMERIC
    )
    - COALESCE(
        SUM(transactions.allocated_amount)
            FILTER (WHERE transactions.payment_type = 'refund'),
        0::NUMERIC
    ) AS net_revenue,
    MAX(transactions.transaction_at) AS last_transaction_at
FROM allocated_transactions AS transactions
JOIN core.airlines AS airline
    ON airline.airline_id = transactions.airline_id
GROUP BY
    airline.airline_id,
    airline.name,
    transactions.reporting_month,
    transactions.currency;

CREATE UNIQUE INDEX uq_mv_airline_monthly_financials_key
    ON core.mv_airline_monthly_financials (
        airline_id,
        reporting_month,
        currency
    );

REVOKE ALL PRIVILEGES
    ON TABLE core.mv_airline_monthly_financials
    FROM PUBLIC, app_user;
GRANT SELECT
    ON TABLE core.mv_airline_monthly_financials
    TO app_user;

COMMIT;
