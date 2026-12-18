import os
from itertools import product
from string import ascii_uppercase
from uuid import uuid4

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.rows import dict_row
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import settings
from scripts.refresh_analytics import refresh_airline_monthly_financials


def _owner_url_for_test_database():
    load_dotenv(".env")
    owner_url = os.environ.get("OWNER_DATABASE_URL")
    if not owner_url:
        pytest.skip("OWNER_DATABASE_URL is required for materialized-view tests")

    owner = make_url(owner_url)
    test = make_url(settings.test_database_url)
    if owner.database != test.database:
        pytest.skip("Owner URL does not target the configured test database")
    if owner.host != test.host:
        if owner.host == "db" and test.host in ("localhost", "127.0.0.1"):
            owner = owner.set(host=test.host, port=test.port)
        else:
            pytest.skip("Owner URL is not reachable at the test database host")

    return owner.render_as_string(hide_password=False)


@pytest.fixture
def owner_database_url():
    return _owner_url_for_test_database()


@pytest.fixture
def owner_connection(owner_database_url):
    connection = psycopg.connect(owner_database_url, row_factory=dict_row)
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


@pytest.fixture
def owner_autocommit_connection(owner_database_url):
    connection = psycopg.connect(
        owner_database_url,
        autocommit=True,
        row_factory=dict_row,
    )
    try:
        yield connection
    finally:
        connection.close()


def _unused_code(connection, table, column, length):
    occupied = {
        row["code"].strip()
        for row in connection.execute(
            f"SELECT {column} AS code FROM core.{table}"
        ).fetchall()
        if row["code"] is not None
    }
    for letters in product(ascii_uppercase, repeat=length):
        candidate = "".join(letters)
        if candidate not in occupied:
            return candidate
    raise AssertionError(f"No unused {table}.{column} code of length {length}")


@pytest.fixture
def financial_records(owner_connection):
    connection = owner_connection
    suffix = uuid4().hex[:12].upper()
    airlines = []
    for carrier_name in ("Materialized Test Airline A", "Materialized Test Airline B"):
        airlines.append(
            connection.execute(
                """
                INSERT INTO core.airlines (iata_code, icao_code, name, country)
                VALUES (%s, %s, %s, 'Testland')
                RETURNING airline_id
                """,
                (
                    _unused_code(connection, "airlines", "iata_code", 2),
                    _unused_code(connection, "airlines", "icao_code", 3),
                    f"{carrier_name} {suffix}",
                ),
            ).fetchone()["airline_id"]
        )

    airports = []
    for index in range(2):
        airports.append(
            connection.execute(
                """
                INSERT INTO core.airports (
                    iata_code, icao_code, name, city, country, timezone
                )
                VALUES (%s, %s, %s, %s, 'Testland', 'UTC')
                RETURNING airport_id
                """,
                (
                    _unused_code(connection, "airports", "iata_code", 3),
                    _unused_code(connection, "airports", "icao_code", 4),
                    f"Materialized Test Airport {index} {suffix}",
                    f"Test City {index} {suffix}",
                ),
            ).fetchone()["airport_id"]
        )

    flights = []
    for index, airline_id in enumerate(airlines):
        aircraft_type_id = connection.execute(
            """
            INSERT INTO core.aircraft_types (manufacturer, model)
            VALUES ('Test Manufacturer', %s)
            RETURNING aircraft_type_id
            """,
            (f"Materialized {suffix}-{index}",),
        ).fetchone()["aircraft_type_id"]
        aircraft_id = connection.execute(
            """
            INSERT INTO core.aircraft (
                airline_id, aircraft_type_id, registration
            )
            VALUES (%s, %s, %s)
            RETURNING aircraft_id
            """,
            (airline_id, aircraft_type_id, f"MV-{suffix}-{index}"),
        ).fetchone()["aircraft_id"]
        cabin_id = connection.execute(
            """
            INSERT INTO core.cabins (
                aircraft_id, cabin_code, cabin_name, seat_count
            )
            VALUES (%s, 'Y', 'Test Economy', 10)
            RETURNING cabin_id
            """,
            (aircraft_id,),
        ).fetchone()["cabin_id"]
        departure = connection.execute(
            """
            INSERT INTO core.flights (
                airline_id, aircraft_id, flight_number,
                departure_airport_id, arrival_airport_id,
                scheduled_departure, scheduled_arrival
            )
            VALUES (
                %s, %s, %s, %s, %s,
                CURRENT_TIMESTAMP + INTERVAL '10 days',
                CURRENT_TIMESTAMP + INTERVAL '12 days'
            )
            RETURNING flight_id
            """,
            (
                airline_id,
                aircraft_id,
                f"MV{suffix[:6]}{index}",
                airports[0],
                airports[1],
            ),
        ).fetchone()
        flight_id = departure["flight_id"]
        fare_class_id = connection.execute(
            """
            INSERT INTO core.fare_classes (
                flight_id, aircraft_id, cabin_id, fare_code,
                fare_name, price, quota
            )
            VALUES (%s, %s, %s, 'TEST', 'Test fare', %s, 10)
            RETURNING fare_class_id
            """,
            (flight_id, aircraft_id, cabin_id, 100 if index == 0 else 300),
        ).fetchone()["fare_class_id"]
        flights.append((flight_id, fare_class_id, 100 if index == 0 else 300))

    user_id = connection.execute(
        """
        INSERT INTO core.users (email, password_hash, full_name)
        VALUES (%s, 'test-hash', %s)
        RETURNING user_id
        """,
        (f"mv-{suffix.lower()}@example.test", f"MV Test User {suffix}"),
    ).fetchone()["user_id"]
    passenger_id = connection.execute(
        """
        INSERT INTO core.passengers (
            user_id, first_name, last_name, birth_date,
            document_type, document_number, issuing_country
        )
        VALUES (%s, 'Test', 'Passenger', DATE '1990-01-01',
                'passport', %s, 'Testland')
        RETURNING passenger_id
        """,
        (user_id, f"MV-{suffix}"),
    ).fetchone()["passenger_id"]

    bookings = {}
    for currency in ("TST", "USD"):
        booking_id = connection.execute(
            """
            INSERT INTO core.bookings (user_id, booking_reference, currency)
            VALUES (%s, %s, %s)
            RETURNING booking_id
            """,
            (user_id, f"MV-{suffix}-{currency}", currency),
        ).fetchone()["booking_id"]
        bookings[currency] = booking_id
        for flight_id, fare_class_id, price in flights:
            connection.execute(
                """
                INSERT INTO core.tickets (
                    booking_id, flight_id, passenger_id, fare_class_id,
                    seat_number, price, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'booked')
                """,
                (
                    booking_id,
                    flight_id,
                    passenger_id,
                    fare_class_id,
                    "1A" if currency == "TST" else "1B",
                    price,
                ),
            )
        connection.execute(
            "UPDATE core.bookings SET status = 'confirmed' WHERE booking_id = %s",
            (booking_id,),
        )
        connection.execute(
            """
            UPDATE core.tickets
            SET status = 'issued', issued_at = CURRENT_TIMESTAMP
            WHERE booking_id = %s
            """,
            (booking_id,),
        )

    connection.execute(
        """
        INSERT INTO core.payments (booking_id, payment_type, status, amount, currency)
        VALUES (%s, 'payment', 'succeeded', 100, 'TST'),
               (%s, 'refund', 'succeeded', 20, 'TST'),
               (%s, 'payment', 'succeeded', 80, 'USD')
        """,
        (bookings["TST"], bookings["TST"], bookings["USD"]),
    )

    return {
        "airline_ids": airlines,
        "booking_id": bookings["TST"],
        "currency_codes": ("TST", "USD"),
    }


def test_materialized_view_exists_and_app_user_can_only_read(db_session):
    view = db_session.execute(
        text(
            """
        SELECT
            matview.ispopulated,
            owner.rolname AS owner_name,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'SELECT')
                AS can_select,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'INSERT')
                AS can_insert,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'UPDATE')
                AS can_update,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'DELETE')
                AS can_delete,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'TRUNCATE')
                AS can_truncate,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'REFERENCES')
                AS can_reference,
            has_table_privilege(current_user, 'core.mv_airline_monthly_financials', 'TRIGGER')
                AS can_trigger,
            has_schema_privilege(current_user, 'core', 'CREATE') AS can_create_objects
        FROM pg_matviews AS matview
        JOIN pg_class AS relation
            ON relation.oid =
                (matview.schemaname || '.' || matview.matviewname)::REGCLASS
        JOIN pg_roles AS owner
            ON owner.oid = relation.relowner
        WHERE matview.schemaname = 'core'
          AND matview.matviewname = 'mv_airline_monthly_financials'
        """
        )
    ).mappings().one()

    assert view["ispopulated"] is True
    assert view["owner_name"] == "owner"
    assert view["can_select"] is True
    assert view["can_insert"] is False
    assert view["can_update"] is False
    assert view["can_delete"] is False
    assert view["can_truncate"] is False
    assert view["can_reference"] is False
    assert view["can_trigger"] is False
    assert view["can_create_objects"] is False

    unique_index = db_session.execute(
        text(
            """
        SELECT idx.indisunique
        FROM pg_index AS idx
        JOIN pg_class AS index_relation ON index_relation.oid = idx.indexrelid
        WHERE index_relation.relname = 'uq_mv_airline_monthly_financials_key'
        """
        )
    ).scalar_one()
    assert unique_index is True
    assert db_session.execute(
        text("SELECT COUNT(*) FROM core.mv_airline_monthly_financials")
    ).scalar_one() >= 0


def test_financial_totals_currency_allocation_and_refresh_staleness(
    owner_connection,
    financial_records,
):
    connection = owner_connection
    refresh_airline_monthly_financials(connection)

    def report_rows():
        return connection.execute(
            """
            SELECT
                airline_id,
                currency,
                booking_count,
                paid_booking_count,
                gross_payments,
                refunds,
                net_revenue,
                last_transaction_at
            FROM core.mv_airline_monthly_financials
            WHERE airline_id = ANY(%s)
            ORDER BY currency, airline_id
            """,
            (financial_records["airline_ids"],),
        ).fetchall()

    initial_rows = report_rows()
    assert len(initial_rows) == 4
    initial = {
        (row["airline_id"], row["currency"]): row
        for row in initial_rows
    }
    airline_a, airline_b = financial_records["airline_ids"]

    assert initial[(airline_a, "TST")]["gross_payments"] == 25
    assert initial[(airline_a, "TST")]["refunds"] == 5
    assert initial[(airline_a, "TST")]["net_revenue"] == 20
    assert initial[(airline_b, "TST")]["gross_payments"] == 75
    assert initial[(airline_b, "TST")]["refunds"] == 15
    assert initial[(airline_b, "TST")]["net_revenue"] == 60
    assert initial[(airline_a, "USD")]["gross_payments"] == 20
    assert initial[(airline_b, "USD")]["gross_payments"] == 60
    assert {row["currency"] for row in initial_rows} == {"TST", "USD"}
    assert sum(row["gross_payments"] for row in initial_rows if row["currency"] == "TST") == 100
    assert sum(row["refunds"] for row in initial_rows if row["currency"] == "TST") == 20

    future_transaction = connection.execute(
        "SELECT CURRENT_TIMESTAMP + INTERVAL '1 hour' AS value"
    ).fetchone()["value"]
    connection.execute(
        """
        INSERT INTO core.payments (
            booking_id, payment_type, status, amount, currency,
            created_at, completed_at
        )
        VALUES (%s, 'payment', 'succeeded', 40, 'TST', %s, %s),
               (%s, 'payment', 'failed', 500, 'TST', %s, %s)
        """,
        (
            financial_records["booking_id"],
            future_transaction,
            future_transaction,
            financial_records["booking_id"],
            future_transaction,
            future_transaction,
        ),
    )
    assert report_rows() == initial_rows

    refresh_airline_monthly_financials(connection)
    refreshed = {
        (row["airline_id"], row["currency"]): row
        for row in report_rows()
    }
    assert refreshed[(airline_a, "TST")]["gross_payments"] == 35
    assert refreshed[(airline_a, "TST")]["refunds"] == 5
    assert refreshed[(airline_a, "TST")]["net_revenue"] == 30
    assert refreshed[(airline_b, "TST")]["gross_payments"] == 105
    assert refreshed[(airline_b, "TST")]["refunds"] == 15
    assert refreshed[(airline_b, "TST")]["net_revenue"] == 90
    assert refreshed[(airline_a, "USD")]["gross_payments"] == 20
    assert refreshed[(airline_b, "USD")]["gross_payments"] == 60
    assert refreshed[(airline_a, "TST")]["paid_booking_count"] == 1
    assert refreshed[(airline_a, "TST")]["last_transaction_at"] == future_transaction


def test_concurrent_refresh_uses_the_unique_index(
    owner_autocommit_connection,
):
    refresh_airline_monthly_financials(
        owner_autocommit_connection,
        concurrently=True,
    )
