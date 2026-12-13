import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


def test_airline_invalid_iata_code(db_session):
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("""
                INSERT INTO core.airlines
                    (iata_code, icao_code, name, country)
                VALUES
                    ('A1', 'AAA', 'Test Airline', 'Germany')
            """)
        )


def test_airline_duplicate_iata_code(db_session):
    db_session.execute(
        text("""
            INSERT INTO core.airlines
                (iata_code, icao_code, name, country)
            VALUES
                ('ZZ', 'ZZZ', 'Test Airline 1', 'Germany')
        """)
    )

    with pytest.raises(IntegrityError):
        db_session.execute(
            text("""
                INSERT INTO core.airlines
                    (iata_code, icao_code, name, country)
                VALUES
                    ('ZZ', 'XXX', 'Test Airline 2', 'France')
            """)
        )


def test_airline_not_null_constraint(db_session):
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("""
                INSERT INTO core.airlines
                    (iata_code, icao_code, name, country)
                VALUES
                    ('XY', 'XYZ', NULL, 'Germany')
            """)
        )


def test_aircraft_foreign_key_constraint(db_session):
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("""
                INSERT INTO core.aircraft
                    (airline_id, aircraft_type_id, registration)
                VALUES
                    (-1, -1, 'TEST-001')
            """)
        )


def test_user_invalid_status(db_session):
    email = f"{uuid.uuid4()}@example.com"

    with pytest.raises(IntegrityError):
        db_session.execute(
            text("""
                INSERT INTO core.users
                    (email, password_hash, full_name, status)
                VALUES
                    (:email, 'test_hash', 'Test User', 'deleted')
            """),
            {"email": email}
        )
