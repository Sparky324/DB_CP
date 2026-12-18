from datetime import date, datetime, timedelta, timezone
from itertools import product
from pathlib import Path
from string import ascii_uppercase
from uuid import uuid4

import pytest
from sqlalchemy import text


ANALYTICS_SQL = (
    Path(__file__).resolve().parents[2] / "db" / "analytics_queries.sql"
)
QUERY_IDS = (
    "Q01",
    "Q02",
    "Q03",
    "Q04",
    "Q05",
    "Q06",
    "Q07",
    "Q08",
    "R01",
    "R02",
)


def _read_queries():
    content = ANALYTICS_SQL.read_text(encoding="utf-8")
    queries = [query.strip() for query in content.split(";") if query.strip()]
    if len(queries) != len(QUERY_IDS):
        raise AssertionError(
            f"Expected {len(QUERY_IDS)} analytics queries, found {len(queries)}"
        )
    return dict(zip(QUERY_IDS, queries, strict=True))


QUERIES = _read_queries()


@pytest.fixture
def analytics_records(db_session):
    suffix = uuid4().hex[:10].upper()
    alphabetic = "".join(
        chr(ord("A") + int(character, 16) % 26)
        for character in uuid4().hex
    )
    existing_codes = db_session.execute(
        text("SELECT iata_code, icao_code FROM core.airlines")
    ).all()
    occupied_iata_codes = {row[0].strip() for row in existing_codes}
    occupied_icao_codes = {row[1].strip() for row in existing_codes}

    def available_code(length, occupied):
        for letters in product(ascii_uppercase, repeat=length):
            code = "".join(letters)
            if code not in occupied:
                occupied.add(code)
                return code
        raise AssertionError(f"No unused airline code with length {length}")

    airline_id = db_session.execute(
        text(
            """
            INSERT INTO core.airlines (iata_code, icao_code, name, country)
            VALUES (:iata, :icao, :name, 'Testland')
            RETURNING airline_id
            """
        ),
        {
            "iata": available_code(2, occupied_iata_codes),
            "icao": available_code(3, occupied_icao_codes),
            "name": f"Analytics Test Airline {suffix}",
        },
    ).scalar_one()

    airport_ids = []
    for index in range(2):
        airport_ids.append(
            db_session.execute(
                text(
                    """
                    INSERT INTO core.airports
                        (iata_code, icao_code, name, city, country, timezone)
                    VALUES
                        (:iata, :icao, :name, :city, 'Testland', 'UTC')
                    RETURNING airport_id
                    """
                ),
                {
                    "iata": alphabetic[index * 3:index * 3 + 3],
                    "icao": alphabetic[index * 4:index * 4 + 4],
                    "name": f"Analytics Test Airport {index} {suffix}",
                    "city": f"Test City {index} {suffix}",
                },
            ).scalar_one()
        )

    aircraft_type_id = db_session.execute(
        text(
            """
            INSERT INTO core.aircraft_types (manufacturer, model)
            VALUES ('Test Manufacturer', :model)
            RETURNING aircraft_type_id
            """
        ),
        {"model": f"Analytics {suffix}"},
    ).scalar_one()
    aircraft_id = db_session.execute(
        text(
            """
            INSERT INTO core.aircraft
                (airline_id, aircraft_type_id, registration)
            VALUES (:airline_id, :aircraft_type_id, :registration)
            RETURNING aircraft_id
            """
        ),
        {
            "airline_id": airline_id,
            "aircraft_type_id": aircraft_type_id,
            "registration": f"AN-{suffix}",
        },
    ).scalar_one()
    cabin_id = db_session.execute(
        text(
            """
            INSERT INTO core.cabins
                (aircraft_id, cabin_code, cabin_name, seat_count)
            VALUES (:aircraft_id, 'Y', 'Test Economy', 10)
            RETURNING cabin_id
            """
        ),
        {"aircraft_id": aircraft_id},
    ).scalar_one()

    departure = datetime.now(timezone.utc) + timedelta(days=10)
    flight_ids = []
    flight_numbers = []
    fare_class_ids = []
    for index in range(4):
        flight_number = f"AN{suffix[:6]}{index}"
        flight_numbers.append(flight_number)
        flight_ids.append(
            db_session.execute(
                text(
                    """
                    INSERT INTO core.flights (
                        airline_id, aircraft_id, flight_number,
                        departure_airport_id, arrival_airport_id,
                        scheduled_departure, scheduled_arrival
                    )
                    VALUES (
                        :airline_id, :aircraft_id, :flight_number,
                        :departure_id, :arrival_id, :departure, :arrival
                    )
                    RETURNING flight_id
                    """
                ),
                {
                    "airline_id": airline_id,
                    "aircraft_id": aircraft_id,
                    "flight_number": flight_number,
                    "departure_id": airport_ids[0],
                    "arrival_id": airport_ids[1],
                    "departure": departure + timedelta(days=index),
                    "arrival": departure + timedelta(days=index, hours=2),
                },
            ).scalar_one()
        )
        fare_class_ids.append(
            db_session.execute(
                text(
                    """
                    INSERT INTO core.fare_classes (
                        flight_id, aircraft_id, cabin_id, fare_code,
                        fare_name, price, quota
                    )
                    VALUES (
                        :flight_id, :aircraft_id, :cabin_id, :fare_code,
                        'Analytics Test Fare', :price, 10
                    )
                    RETURNING fare_class_id
                    """
                ),
                {
                    "flight_id": flight_ids[-1],
                    "aircraft_id": aircraft_id,
                    "cabin_id": cabin_id,
                    "fare_code": f"TEST{index}",
                    "price": 100 if index == 0 else 200,
                },
            ).scalar_one()
        )

    secondary_airline_id = db_session.execute(
        text(
            """
            INSERT INTO core.airlines (iata_code, icao_code, name, country)
            VALUES (:iata, :icao, :name, 'Testland')
            RETURNING airline_id
            """
        ),
        {
            "iata": available_code(2, occupied_iata_codes),
            "icao": available_code(3, occupied_icao_codes),
            "name": f"Analytics Secondary Airline {suffix}",
        },
    ).scalar_one()
    secondary_type_id = db_session.execute(
        text(
            """
            INSERT INTO core.aircraft_types (manufacturer, model)
            VALUES ('Test Manufacturer', :model)
            RETURNING aircraft_type_id
            """
        ),
        {"model": f"Analytics Secondary {suffix}"},
    ).scalar_one()
    secondary_aircraft_id = db_session.execute(
        text(
            """
            INSERT INTO core.aircraft
                (airline_id, aircraft_type_id, registration)
            VALUES (:airline_id, :aircraft_type_id, :registration)
            RETURNING aircraft_id
            """
        ),
        {
            "airline_id": secondary_airline_id,
            "aircraft_type_id": secondary_type_id,
            "registration": f"AN-S-{suffix}",
        },
    ).scalar_one()
    secondary_cabin_id = db_session.execute(
        text(
            """
            INSERT INTO core.cabins
                (aircraft_id, cabin_code, cabin_name, seat_count)
            VALUES (:aircraft_id, 'Y', 'Test Economy', 10)
            RETURNING cabin_id
            """
        ),
        {"aircraft_id": secondary_aircraft_id},
    ).scalar_one()
    secondary_flight_number = f"AS{suffix[:6]}0"
    secondary_flight_id = db_session.execute(
        text(
            """
            INSERT INTO core.flights (
                airline_id, aircraft_id, flight_number,
                departure_airport_id, arrival_airport_id,
                scheduled_departure, scheduled_arrival
            )
            VALUES (
                :airline_id, :aircraft_id, :flight_number,
                :departure_id, :arrival_id, :departure, :arrival
            )
            RETURNING flight_id
            """
        ),
        {
            "airline_id": secondary_airline_id,
            "aircraft_id": secondary_aircraft_id,
            "flight_number": secondary_flight_number,
            "departure_id": airport_ids[0],
            "arrival_id": airport_ids[1],
            "departure": departure + timedelta(days=4),
            "arrival": departure + timedelta(days=4, hours=2),
        },
    ).scalar_one()
    secondary_fare_class_id = db_session.execute(
        text(
            """
            INSERT INTO core.fare_classes (
                flight_id, aircraft_id, cabin_id, fare_code,
                fare_name, price, quota
            )
            VALUES (
                :flight_id, :aircraft_id, :cabin_id, 'SHARED',
                'Shared booking test fare', 100, 10
            )
            RETURNING fare_class_id
            """
        ),
        {
            "flight_id": secondary_flight_id,
            "aircraft_id": secondary_aircraft_id,
            "cabin_id": secondary_cabin_id,
        },
    ).scalar_one()

    user_id = db_session.execute(
        text(
            """
            INSERT INTO core.users (email, password_hash, full_name)
            VALUES (:email, 'test-hash', :full_name)
            RETURNING user_id
            """
        ),
        {
            "email": f"analytics-{suffix.lower()}@example.test",
            "full_name": f"Analytics Test User {suffix}",
        },
    ).scalar_one()

    booking_ids = []
    passenger_ids = []
    for index, currency in enumerate(("TST", "USD", "TST")):
        passenger_id = db_session.execute(
            text(
                """
                INSERT INTO core.passengers (
                    user_id, first_name, last_name, birth_date,
                    document_type, document_number, issuing_country
                )
                VALUES (
                    :user_id, 'Test', :last_name, :birth_date,
                    'passport', :document_number, 'Testland'
                )
                RETURNING passenger_id
                """
            ),
            {
                "user_id": user_id,
                "last_name": f"Passenger{index}",
                "birth_date": date(1990, 1, 1),
                "document_number": f"AN-{suffix}-{index}",
            },
        ).scalar_one()
        passenger_ids.append(passenger_id)
        booking_id = db_session.execute(
            text(
                """
                INSERT INTO core.bookings (
                    user_id, booking_reference, currency
                )
                VALUES (:user_id, :reference, :currency)
                RETURNING booking_id
                """
            ),
            {
                "user_id": user_id,
                "reference": f"AN-{suffix}-{index}",
                "currency": currency,
            },
        ).scalar_one()
        booking_ids.append(booking_id)
        db_session.execute(
            text(
                """
                INSERT INTO core.tickets (
                    booking_id, flight_id, passenger_id, fare_class_id,
                    seat_number, price, status
                )
                VALUES (
                    :booking_id, :flight_id, :passenger_id, :fare_class_id,
                    '1A', :price, 'booked'
                )
                """
            ),
            {
                "booking_id": booking_id,
                "flight_id": flight_ids[index],
                "passenger_id": passenger_id,
                "fare_class_id": fare_class_ids[index],
                "price": 100 if index == 0 else 200,
            },
        )
        if index == 0:
            db_session.execute(
                text(
                    """
                    INSERT INTO core.tickets (
                        booking_id, flight_id, passenger_id, fare_class_id,
                        seat_number, price, status
                    )
                    VALUES (
                        :booking_id, :flight_id, :passenger_id, :fare_class_id,
                        '1B', 100, 'booked'
                    )
                    """
                ),
                {
                    "booking_id": booking_id,
                    "flight_id": secondary_flight_id,
                    "passenger_id": passenger_id,
                    "fare_class_id": secondary_fare_class_id,
                },
            )
        db_session.execute(
            text(
                """
                UPDATE core.bookings
                SET status = :status
                WHERE booking_id = :booking_id
                """
            ),
            {
                "status": "confirmed",
                "booking_id": booking_id,
            },
        )
        db_session.execute(
            text(
                """
                UPDATE core.tickets
                SET status = 'issued', issued_at = CURRENT_TIMESTAMP
                WHERE booking_id = :booking_id
                """
            ),
            {"booking_id": booking_id},
        )
        if index == 0:
            db_session.execute(
                text(
                    """
                    UPDATE core.bookings
                    SET status = 'partially_refunded'
                    WHERE booking_id = :booking_id
                    """
                ),
                {"booking_id": booking_id},
            )
        db_session.execute(
            text(
                """
                INSERT INTO core.payments (
                    booking_id, payment_type, status, amount, currency
                )
                VALUES (:booking_id, 'payment', 'succeeded', :amount, :currency)
                """
            ),
            {
                "booking_id": booking_id,
                "amount": 100 if index == 0 else 200,
                "currency": currency,
            },
        )

    db_session.execute(
        text(
            """
            INSERT INTO core.payments (
                booking_id, payment_type, status, amount, currency
            )
            VALUES (:booking_id, 'refund', 'succeeded', 20, 'TST')
            """
        ),
        {"booking_id": booking_ids[0]},
    )
    db_session.execute(
        text(
            """
            INSERT INTO core.payments (
                booking_id, payment_type, status, amount, currency
            )
            VALUES (:booking_id, 'payment', 'failed', 500, 'TST')
            """
        ),
        {"booking_id": booking_ids[0]},
    )

    return {
        "airline_id": airline_id,
        "secondary_airline_id": secondary_airline_id,
        "test_currency": "TST",
        "flight_ids": flight_ids,
        "flight_numbers": flight_numbers,
        "fare_class_ids": fare_class_ids,
        "booking_ids": booking_ids,
    }


def test_all_analytics_queries_execute_and_return_rows(
    db_session,
    analytics_records,
):
    assert set(QUERIES) == {
        "Q01", "Q02", "Q03", "Q04", "Q05",
        "Q06", "Q07", "Q08", "R01", "R02",
    }

    for query_id, query in QUERIES.items():
        result = db_session.execute(text(query))
        assert result.keys(), f"{query_id} returned no columns"
        rows = result.mappings().all()
        assert rows, f"{query_id} returned no rows"

        if query_id == "Q06":
            assert any(
                row["flight_number"] == analytics_records["flight_numbers"][3]
                for row in rows
            )
        elif query_id == "Q07":
            assert any(
                row["completed_booking_count"] == 2
                and row["currency"] == analytics_records["test_currency"]
                for row in rows
            )


def test_flight_load_reports_known_capacity_and_sales(
    db_session,
    analytics_records,
):
    rows = db_session.execute(text(QUERIES["Q01"])).mappings().all()
    flight = next(
        row for row in rows
        if row["flight_number"] == analytics_records["flight_numbers"][0]
    )

    assert flight["total_seats"] == 10
    assert flight["sold_tickets"] == 1
    assert flight["active_bookings"] == 1
    assert flight["available_seats"] == 9
    assert flight["load_percentage"] == 10


def test_payment_trend_separates_successful_payments_and_refunds(
    db_session,
    analytics_records,
):
    rows = db_session.execute(text(QUERIES["Q03"])).mappings().all()
    test_currency = next(
        row for row in rows
        if row["currency"] == analytics_records["test_currency"]
    )

    assert test_currency["gross_payments"] == 300
    assert test_currency["refunds"] == 20
    assert test_currency["net_cashflow"] == 280
    assert test_currency["paid_booking_count"] == 2


def test_fare_class_sales_report_has_known_ticket_value(
    db_session,
    analytics_records,
):
    rows = db_session.execute(text(QUERIES["Q08"])).mappings().all()
    fare_sales = next(
        row for row in rows
        if row["flight_number"] == analytics_records["flight_numbers"][0]
    )

    assert fare_sales["fare_code"] == "TEST0"
    assert fare_sales["currency"] == "TST"
    assert fare_sales["active_ticket_count"] == 1
    assert fare_sales["active_booking_count"] == 1
    assert fare_sales["active_ticket_value"] == 100


def test_financial_report_aggregates_currency_and_refunds(
    db_session,
    analytics_records,
):
    rows = db_session.execute(text(QUERIES["R02"])).mappings().all()
    test_currency = next(
        row
        for row in rows
        if row["airline_id"] == analytics_records["airline_id"]
        and row["currency"] == analytics_records["test_currency"]
    )

    assert test_currency["gross_payments"] == 250
    assert test_currency["refunds"] == 10
    assert test_currency["net_revenue"] == 240
    assert test_currency["paid_booking_count"] == 2
    assert test_currency["refunded_booking_count"] == 1

    secondary_currency = next(
        row
        for row in rows
        if row["airline_id"] == analytics_records["secondary_airline_id"]
        and row["currency"] == analytics_records["test_currency"]
    )
    assert secondary_currency["gross_payments"] == 50
    assert secondary_currency["refunds"] == 10
    assert secondary_currency["net_revenue"] == 40
