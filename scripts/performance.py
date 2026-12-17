import argparse
import os
import time
from datetime import datetime, timedelta, timezone

import psycopg
from dotenv import load_dotenv


PERFORMANCE_INDEXES = (
    ("idx_tickets_fare_class_status",
     "CREATE INDEX IF NOT EXISTS idx_tickets_fare_class_status "
     "ON core.tickets (fare_class_id, status)"),
    ("idx_tickets_flight_status",
     "CREATE INDEX IF NOT EXISTS idx_tickets_flight_status "
     "ON core.tickets (flight_id, status)"),
    ("idx_bookings_status_created",
     "CREATE INDEX IF NOT EXISTS idx_bookings_status_created "
     "ON core.bookings (status, created_at DESC)"),
    ("idx_payments_booking_status",
     "CREATE INDEX IF NOT EXISTS idx_payments_booking_status "
     "ON core.payments (booking_id, status)"),
)

REDUNDANT_INDEXES = (
    ("idx_tickets_fare_class",
     "CREATE INDEX IF NOT EXISTS idx_tickets_fare_class "
     "ON core.tickets (fare_class_id)"),
    ("idx_payments_booking",
     "CREATE INDEX IF NOT EXISTS idx_payments_booking "
     "ON core.payments (booking_id)"),
)


def _drop_new(conn):
    for name, _ in PERFORMANCE_INDEXES:
        conn.execute(f"DROP INDEX IF EXISTS core.{name}")


def _create_new(conn):
    for _, statement in PERFORMANCE_INDEXES:
        conn.execute(statement)


def _drop_redundant(conn):
    for name, _ in REDUNDANT_INDEXES:
        conn.execute(f"DROP INDEX IF EXISTS core.{name}")


def _create_redundant(conn):
    for _, statement in REDUNDANT_INDEXES:
        conn.execute(statement)


def _resolve_params(conn):
    fare_class_id = conn.execute(
        "SELECT t.fare_class_id FROM core.tickets AS t "
        "GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"
    ).fetchone()[0]
    flight_id = conn.execute(
        "SELECT t.flight_id FROM core.tickets AS t "
        "GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"
    ).fetchone()[0]
    return {
        "fare_class_id": fare_class_id,
        "flight_id": flight_id,
        "search_from": datetime.now(timezone.utc) - timedelta(days=90),
    }


def _build_queries(p):
    active = "('booked','issued','checked_in')"
    return [
        ("P1", f"""
            SELECT COUNT(*)
            FROM core.tickets
            WHERE fare_class_id = {p['fare_class_id']}
              AND status IN {active}
        """),
        ("P2", f"""
            SELECT b.booking_id, b.booking_reference, b.total_amount,
                (SELECT COALESCE(SUM(CASE WHEN p.payment_type = 'payment'
                        THEN p.amount ELSE -p.amount END), 0)
                 FROM core.payments AS p
                 WHERE p.booking_id = b.booking_id
                   AND p.status = 'succeeded') AS paid_amount
            FROM core.bookings AS b
            WHERE b.status = 'confirmed'
              AND b.created_at >= '{p['search_from'].isoformat()}'
            ORDER BY b.created_at DESC, b.booking_id DESC
            LIMIT 50
        """),
        ("P3", f"""
            SELECT *
            FROM core.v_flight_availability
            WHERE flight_id = {p['flight_id']}
        """),
        ("P4", f"""
            SELECT COUNT(*)
            FROM core.tickets
            WHERE flight_id = {p['flight_id']}
              AND status IN {active}
        """),
    ]


def _explain(conn, sql):
    plan = {}
    for _ in range(5):
        top = conn.execute(
            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql
        ).fetchone()[0][0]
        node = top["Plan"]
        ms = round(top["Execution Time"], 3)
        if not plan or ms < plan["ms"]:
            plan = {
                "ms": ms,
                "buffers": node["Shared Hit Blocks"]
                + node["Shared Read Blocks"],
            }
    return plan


def run_analyze(conn):
    queries = _build_queries(_resolve_params(conn))
    facts = {
        table: conn.execute(f"SELECT COUNT(*) FROM core.{table}").fetchone()[0]
        for table in ("tickets", "bookings", "payments", "flights")
    }
    print("rows: " + ", ".join(f"{k}={v}" for k, v in facts.items()))

    _drop_new(conn)
    _create_redundant(conn)
    before = {label: _explain(conn, sql) for label, sql in queries}

    _drop_redundant(conn)
    _create_new(conn)
    for table in ("tickets", "bookings", "payments"):
        conn.execute(f"ANALYZE core.{table}")
    after = {label: _explain(conn, sql) for label, sql in queries}

    print(f"{'':4} {'before ms':>10} {'after ms':>10} "
          f"{'speedup':>8} {'buffers':>12}")
    for label, _ in queries:
        b, a = before[label], after[label]
        speedup = round(b["ms"] / a["ms"], 1) if a["ms"] else "-"
        print(f"{label:4} {b['ms']:>10} {a['ms']:>10} "
              f"{speedup:>7}x {b['buffers']:>5}/{a['buffers']:<6}")


def _insert_batch(conn, rows, tag):
    seconds = None
    try:
        with conn.transaction():
            user_id = conn.execute(
                "SELECT user_id FROM core.users ORDER BY user_id LIMIT 1"
            ).fetchone()[0]
            booking_id = conn.execute(
                "INSERT INTO core.bookings (user_id, booking_reference, status) "
                "VALUES (%s, %s, 'pending') RETURNING booking_id",
                (user_id, f"PERF-{tag}"),
            ).fetchone()[0]
            flight_id, aircraft_id, cabin_id = conn.execute(
                "SELECT f.flight_id, f.aircraft_id, c.cabin_id "
                "FROM core.flights AS f "
                "JOIN core.cabins AS c ON c.aircraft_id = f.aircraft_id "
                "ORDER BY f.flight_id LIMIT 1"
            ).fetchone()
            fare_class_id = conn.execute(
                "INSERT INTO core.fare_classes (flight_id, aircraft_id, "
                "cabin_id, fare_code, fare_name, price, quota) "
                "VALUES (%s, %s, %s, %s, 'Performance benchmark', "
                "100.00, %s) RETURNING fare_class_id",
                (flight_id, aircraft_id, cabin_id, f"PERF{tag[-6:]}", rows),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO core.passengers (user_id, first_name, "
                "last_name, birth_date, document_type, document_number, "
                "issuing_country) SELECT %s, 'Perf', 'Bench', "
                "DATE '1990-01-01', 'passport', %s || '-' || g, 'Germany' "
                "FROM generate_series(1, %s) AS g",
                (user_id, f"PERF{tag}", rows),
            )
            started = time.perf_counter()
            conn.execute(
                "INSERT INTO core.tickets (booking_id, flight_id, "
                "passenger_id, fare_class_id, price, status) "
                "SELECT %s, %s, passenger_id, %s, 100.00, 'booked' "
                "FROM core.passengers WHERE document_number LIKE %s",
                (booking_id, flight_id, fare_class_id, f"PERF{tag}-%"),
            )
            seconds = round(time.perf_counter() - started, 3)
            raise psycopg.Rollback()
    except psycopg.Rollback:
        pass
    return seconds


def run_write(conn, rows):
    _create_new(conn)
    after = _insert_batch(conn, rows, datetime.now(timezone.utc).strftime("%H%M%S%f"))
    before = None
    try:
        with conn.transaction():
            _drop_new(conn)
            _create_redundant(conn)
            before = _insert_batch(
                conn, rows, "B" + datetime.now(timezone.utc).strftime("%H%M%S%f")
            )
            raise psycopg.Rollback()
    except psycopg.Rollback:
        pass

    print(f"insert {rows} tickets: before={before}s after={after}s "
          f"overhead={round(after / before, 2)}x")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=("analyze", "write"), default="analyze"
    )
    parser.add_argument("--rows", type=int, default=2000)
    args = parser.parse_args()

    load_dotenv()
    with psycopg.connect(
        os.environ["OWNER_DATABASE_URL"], autocommit=True
    ) as conn:
        if args.mode == "analyze":
            run_analyze(conn)
        else:
            run_write(conn, args.rows)


if __name__ == "__main__":
    main()

