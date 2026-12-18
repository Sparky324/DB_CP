import string
import uuid
import random

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


def create_user(db_session):
    email = f"{uuid.uuid4()}@example.com"

    result = db_session.execute(
        text("""
            INSERT INTO core.users
                (email, password_hash, full_name)
            VALUES
                (:email, 'test_hash', 'Test User')
            RETURNING user_id
        """),
        {"email": email}
    )

    return result.scalar_one()


def test_delete_user_sets_passenger_user_id_null(owner_db_session):
    user_id = create_user(owner_db_session)

    result = owner_db_session.execute(
        text("""
            INSERT INTO core.passengers
                (user_id, first_name, last_name, birth_date,
                 document_type, document_number, issuing_country)
            VALUES
                (:user_id, 'Ivan', 'Petrov', '1995-05-10',
                 'passport', 'TEST123', 'Germany')
            RETURNING passenger_id
        """),
        {"user_id": user_id}
    )

    passenger_id = result.scalar_one()

    owner_db_session.execute(
        text("DELETE FROM core.users WHERE user_id = :user_id"),
        {"user_id": user_id}
    )

    result = owner_db_session.execute(
        text("""
            SELECT user_id
            FROM core.passengers
            WHERE passenger_id = :passenger_id
        """),
        {"passenger_id": passenger_id}
    )

    assert result.scalar_one() is None


def test_delete_import_batch_cascades_to_errors(owner_db_session):
    result = owner_db_session.execute(
        text("""
            INSERT INTO staging.import_batches (source_name)
            VALUES ('test_import')
            RETURNING batch_id
        """)
    )

    batch_id = result.scalar_one()

    owner_db_session.execute(
        text("""
            INSERT INTO staging.import_errors
                (batch_id, row_number, error_message)
            VALUES
                (:batch_id, 1, 'Test error')
        """),
        {"batch_id": batch_id}
    )

    owner_db_session.execute(
        text("""
            DELETE FROM staging.import_batches
            WHERE batch_id = :batch_id
        """),
        {"batch_id": batch_id}
    )

    result = owner_db_session.execute(
        text("""
            SELECT COUNT(*)
            FROM staging.import_errors
            WHERE batch_id = :batch_id
        """),
        {"batch_id": batch_id}
    )

    assert result.scalar_one() == 0


def test_delete_airline_restricted_by_aircraft(db_session):
    iata_code = ''.join(random.choices(string.ascii_uppercase, k=2))
    icao_code = ''.join(random.choices(string.ascii_uppercase, k=3))

    result = db_session.execute(
        text("""
            INSERT INTO core.airlines
                (iata_code, icao_code, name, country)
            VALUES
                (:iata_code, :icao_code, 'Test Airline', 'Germany')
            RETURNING airline_id
        """),
        {
            "iata_code": iata_code,
            "icao_code": icao_code
        }
    )

    airline_id = result.scalar_one()

    result = db_session.execute(
        text("""
            INSERT INTO core.aircraft_types (manufacturer, model)
            VALUES ('Test Manufacturer', 'Test Model')
            RETURNING aircraft_type_id
        """)
    )

    aircraft_type_id = result.scalar_one()

    db_session.execute(
        text("""
            INSERT INTO core.aircraft
                (airline_id, aircraft_type_id, registration)
            VALUES
                (:airline_id, :aircraft_type_id, 'TEST-RESTRICT')
        """),
        {
            "airline_id": airline_id,
            "aircraft_type_id": aircraft_type_id
        }
    )

    with pytest.raises(IntegrityError):
        db_session.execute(
            text("""
                DELETE FROM core.airlines
                WHERE airline_id = :airline_id
            """),
            {"airline_id": airline_id}
        )