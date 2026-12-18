from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import app
from app.schemas.bookings import BookingCreate
from app.services.bookings import (
    confirm_booking,
    create_booking,
    pay_and_confirm_booking,
)


def _code(length: int) -> str:
    return "".join(
        chr(ord("A") + int(char, 16) % 26)
        for char in uuid4().hex[:length]
    )


def _insert_airport(connection, name: str) -> int:
    for _ in range(20):
        airport_id = connection.execute(
            text("""
                INSERT INTO core.airports (
                    iata_code, name, city, country, timezone
                )
                VALUES (:iata, :name, 'Test City', 'Test Country', 'UTC')
                ON CONFLICT DO NOTHING
                RETURNING airport_id
            """),
            {"iata": _code(3), "name": name}
        ).scalar_one_or_none()
        if airport_id is not None:
            return airport_id

    raise RuntimeError("Unable to allocate a unique test airport code")


def _seed_context(
    engine,
    *,
    quota: int = 10,
    users: int = 1,
    passengers_per_user: int = 1
) -> dict:
    with engine.begin() as connection:
        version, database_name = connection.execute(
            text("SELECT current_setting('server_version_num'), current_database()")
        ).one()
        assert version.startswith("16"), f"Expected PostgreSQL 16, got {version}"
        assert database_name != "airline_db", (
            "Concurrency tests must use the isolated test database"
        )

        for _ in range(20):
            airline_id = connection.execute(
                text("""
                    INSERT INTO core.airlines (
                        iata_code, icao_code, name, country
                    )
                    VALUES (:iata, :icao, 'Concurrency Test Airline', 'Test')
                    ON CONFLICT DO NOTHING
                    RETURNING airline_id
                """),
                {"iata": _code(2), "icao": _code(3)}
            ).scalar_one_or_none()
            if airline_id is not None:
                break
        else:
            raise RuntimeError("Unable to allocate unique test airline codes")

        aircraft_type_id = connection.execute(
            text("""
                INSERT INTO core.aircraft_types (manufacturer, model)
                VALUES ('Concurrency Tests', :model)
                RETURNING aircraft_type_id
            """),
            {"model": f"Test-{uuid4().hex}"}
        ).scalar_one()
        aircraft_id = connection.execute(
            text("""
                INSERT INTO core.aircraft (
                    airline_id, aircraft_type_id, registration
                )
                VALUES (:airline_id, :type_id, :registration)
                RETURNING aircraft_id
            """),
            {
                "airline_id": airline_id,
                "type_id": aircraft_type_id,
                "registration": f"T-{uuid4().hex[:12]}"
            }
        ).scalar_one()
        cabin_id = connection.execute(
            text("""
                INSERT INTO core.cabins (
                    aircraft_id, cabin_code, cabin_name, seat_count
                )
                VALUES (:aircraft_id, 'Y', 'Test Economy', 20)
                RETURNING cabin_id
            """),
            {"aircraft_id": aircraft_id}
        ).scalar_one()
        departure_id = _insert_airport(connection, "Concurrency Test Departure")
        arrival_id = _insert_airport(connection, "Concurrency Test Arrival")
        departure = datetime.now(timezone.utc) + timedelta(days=14)
        flight_id = connection.execute(
            text("""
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
            """),
            {
                "airline_id": airline_id,
                "aircraft_id": aircraft_id,
                "flight_number": f"T{uuid4().hex[:8].upper()}",
                "departure_id": departure_id,
                "arrival_id": arrival_id,
                "departure": departure,
                "arrival": departure + timedelta(hours=2)
            }
        ).scalar_one()
        fare_class_id = connection.execute(
            text("""
                INSERT INTO core.fare_classes (
                    flight_id, aircraft_id, cabin_id, fare_code,
                    fare_name, price, quota
                )
                VALUES (
                    :flight_id, :aircraft_id, :cabin_id, 'TEST',
                    'Concurrency Test', 100.00, :quota
                )
                RETURNING fare_class_id
            """),
            {
                "flight_id": flight_id,
                "aircraft_id": aircraft_id,
                "cabin_id": cabin_id,
                "quota": quota
            }
        ).scalar_one()

        user_ids = []
        passenger_ids = []
        for user_index in range(users):
            user_id = connection.execute(
                text("""
                    INSERT INTO core.users (
                        email, password_hash, full_name
                    )
                    VALUES (:email, 'test-hash', 'Concurrency Test User')
                    RETURNING user_id
                """),
                {"email": f"{uuid4().hex}@example.test"}
            ).scalar_one()
            user_ids.append(user_id)
            user_passengers = []
            for _ in range(passengers_per_user):
                passenger_id = connection.execute(
                    text("""
                        INSERT INTO core.passengers (
                            user_id, first_name, last_name, birth_date,
                            document_type, document_number, issuing_country
                        )
                        VALUES (
                            :user_id, 'Test', 'Passenger', '1990-01-01',
                            'passport', :document_number, 'Test'
                        )
                        RETURNING passenger_id
                    """),
                    {
                        "user_id": user_id,
                        "document_number": uuid4().hex
                    }
                ).scalar_one()
                user_passengers.append(passenger_id)
            passenger_ids.append(user_passengers)

    return {
        "flight_id": flight_id,
        "fare_class_id": fare_class_id,
        "user_ids": user_ids,
        "passenger_ids": passenger_ids
    }


def _create_pending_booking(engine, context: dict, user_index: int = 0) -> tuple[int, int]:
    with engine.begin() as connection:
        booking_id = connection.execute(
            text("""
                INSERT INTO core.bookings (
                    user_id, booking_reference, expires_at, total_amount
                )
                VALUES (
                    :user_id, :reference,
                    CURRENT_TIMESTAMP + INTERVAL '1 hour', 100.00
                )
                RETURNING booking_id
            """),
            {
                "user_id": context["user_ids"][user_index],
                "reference": f"T{uuid4().hex[:18].upper()}"
            }
        ).scalar_one()
        ticket_id = connection.execute(
            text("""
                INSERT INTO core.tickets (
                    booking_id, flight_id, passenger_id,
                    fare_class_id, price, status
                )
                VALUES (
                    :booking_id, :flight_id, :passenger_id,
                    :fare_class_id, 100.00, 'booked'
                )
                RETURNING ticket_id
            """),
            {
                "booking_id": booking_id,
                "flight_id": context["flight_id"],
                "passenger_id": context["passenger_ids"][user_index][0],
                "fare_class_id": context["fare_class_id"]
            }
        ).scalar_one()
    return booking_id, ticket_id


def _session(engine, application_name: str) -> Session:
    session = Session(bind=engine, autoflush=False, autocommit=False)
    session.execute(
        text("SELECT set_config('application_name', :name, false)"),
        {"name": application_name}
    )
    session.execute(text("SET lock_timeout = '8s'"))
    session.execute(text("SET statement_timeout = '15s'"))
    return session


def _wait_for_lock(engine, application_name: str, timeout: float = 6) -> str:
    deadline = monotonic() + timeout
    last_activity = None
    with engine.connect() as observer:
        while monotonic() < deadline:
            last_activity = observer.execute(
                text("""
                    SELECT state, wait_event_type, wait_event
                    FROM pg_stat_activity
                    WHERE application_name = :application_name
                """),
                {"application_name": application_name}
            ).first()
            if (
                last_activity is not None
                and last_activity.wait_event_type == "Lock"
                and last_activity.wait_event is not None
            ):
                return last_activity.wait_event
            sleep(0.01)

    raise AssertionError(
        f"Connection {application_name!r} did not enter a lock wait; "
        f"last activity was {last_activity!r}"
    )


def _booking_payload(context: dict, user_index: int) -> BookingCreate:
    return BookingCreate(
        user_id=context["user_ids"][user_index],
        flight_id=context["flight_id"],
        fare_class_id=context["fare_class_id"],
        passenger_ids=[context["passenger_ids"][user_index][0]]
    )


def test_concurrent_booking_of_last_seat(test_engine, owner_engine):
    context = _seed_context(test_engine, quota=1, users=2)
    lock_ready = Event()
    release_winner = Event()
    loser_calling = Event()
    winner_payload = _booking_payload(context, 0)
    loser_payload = _booking_payload(context, 1)

    def winner():
        db = _session(test_engine, "concurrency-quota-winner")
        try:
            pid, isolation = db.execute(
                text("""
                    SELECT pg_backend_pid(),
                           current_setting('transaction_isolation')
                """)
            ).one()
            db.execute(
                text("""
                    SELECT fare_class_id
                    FROM core.fare_classes
                    WHERE fare_class_id = :fare_class_id
                    FOR UPDATE
                """),
                {"fare_class_id": context["fare_class_id"]}
            )
            lock_ready.set()
            if not release_winner.wait(timeout=10):
                raise TimeoutError("Winner was not released from the test lock")
            booking = create_booking(db, winner_payload)
            return pid, isolation, booking.booking_id, None
        except Exception:
            release_winner.set()
            raise
        finally:
            db.close()

    def loser():
        if not lock_ready.wait(timeout=8):
            raise TimeoutError("Winner did not acquire the quota row lock")
        db = _session(test_engine, "concurrency-quota-loser")
        try:
            pid, isolation = db.execute(
                text("""
                    SELECT pg_backend_pid(),
                           current_setting('transaction_isolation')
                """)
            ).one()
            loser_calling.set()
            try:
                booking = create_booking(db, loser_payload)
                return pid, isolation, booking.booking_id, None
            except HTTPException as error:
                return pid, isolation, None, error.status_code
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        winner_future = executor.submit(winner)
        assert lock_ready.wait(timeout=8)
        loser_future = executor.submit(loser)
        try:
            assert loser_calling.wait(timeout=8)
            wait_event = _wait_for_lock(
                test_engine,
                "concurrency-quota-loser"
            )
        finally:
            release_winner.set()
        winner_result = winner_future.result(timeout=15)
        loser_result = loser_future.result(timeout=15)

    assert winner_result[0] != loser_result[0]
    assert winner_result[1] == loser_result[1] == "read committed"
    assert winner_result[2] is not None
    assert loser_result[2] is None
    assert loser_result[3] == 409
    assert wait_event == "transactionid" or wait_event.startswith("tuple")

    with owner_engine.connect() as connection:
        active_tickets, booking_count, ticket_count, total_amount = connection.execute(
            text("""
                SELECT
                    COUNT(*) FILTER (
                        WHERE ticket.status IN ('booked', 'issued', 'checked_in')
                    ),
                    COUNT(DISTINCT booking.booking_id),
                    COUNT(ticket.ticket_id),
                    COALESCE(SUM(booking.total_amount), 0)
                FROM core.bookings AS booking
                LEFT JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.user_id = ANY(:user_ids)
            """),
            {"user_ids": context["user_ids"]}
        ).one()
        audit_bookings, audit_tickets = connection.execute(
            text("""
                SELECT
                    COUNT(*) FILTER (
                        WHERE table_name = 'bookings'
                          AND operation = 'INSERT'
                    ),
                    COUNT(*) FILTER (
                        WHERE table_name = 'tickets'
                          AND operation = 'INSERT'
                    )
                FROM audit.audit_log
                WHERE (
                    table_name = 'bookings'
                    AND new_data ->> 'user_id' = ANY(:user_ids_text)
                )
                OR table_name = 'tickets'
                   AND new_data ->> 'booking_id' IN (
                       SELECT booking_id::text
                       FROM core.bookings
                       WHERE user_id = ANY(:user_ids)
                   )
            """),
            {
                "user_ids": context["user_ids"],
                "user_ids_text": [str(user_id) for user_id in context["user_ids"]]
            }
        ).one()

    assert (active_tickets, booking_count, ticket_count, total_amount) == (
        1, 1, 1, Decimal("100.00")
    )
    assert (audit_bookings, audit_tickets) == (1, 1)


def test_concurrent_confirmation_of_same_booking(test_engine, owner_engine):
    context = _seed_context(test_engine)
    booking_id, ticket_id = _create_pending_booking(test_engine, context)
    with test_engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO core.payments (
                    booking_id, payment_type, status, amount,
                    currency, external_reference, completed_at
                )
                VALUES (
                    :booking_id, 'payment', 'succeeded', 100.00,
                    'EUR', :reference, CURRENT_TIMESTAMP
                )
            """),
            {"booking_id": booking_id, "reference": f"SIM-{uuid4().hex}"}
        )

    lock_ready = Event()
    release_winner = Event()
    loser_calling = Event()

    def winner():
        db = _session(test_engine, "concurrency-confirm-winner")
        try:
            pid, isolation = db.execute(
                text("""
                    SELECT pg_backend_pid(),
                           current_setting('transaction_isolation')
                """)
            ).one()
            db.execute(
                text("""
                    SELECT booking_id
                    FROM core.bookings
                    WHERE booking_id = :booking_id
                    FOR UPDATE
                """),
                {"booking_id": booking_id}
            )
            lock_ready.set()
            if not release_winner.wait(timeout=10):
                raise TimeoutError("Winner was not released from the test lock")
            booking = confirm_booking(db, booking_id)
            return pid, isolation, booking.status, None
        except Exception:
            release_winner.set()
            raise
        finally:
            db.close()

    def loser():
        if not lock_ready.wait(timeout=8):
            raise TimeoutError("Winner did not acquire the booking row lock")
        db = _session(test_engine, "concurrency-confirm-loser")
        try:
            pid, isolation = db.execute(
                text("""
                    SELECT pg_backend_pid(),
                           current_setting('transaction_isolation')
                """)
            ).one()
            loser_calling.set()
            try:
                booking = confirm_booking(db, booking_id)
                return pid, isolation, booking.status, None
            except HTTPException as error:
                return pid, isolation, None, error.status_code
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        winner_future = executor.submit(winner)
        assert lock_ready.wait(timeout=8)
        loser_future = executor.submit(loser)
        try:
            assert loser_calling.wait(timeout=8)
            wait_event = _wait_for_lock(
                test_engine,
                "concurrency-confirm-loser"
            )
        finally:
            release_winner.set()
        winner_result = winner_future.result(timeout=15)
        loser_result = loser_future.result(timeout=15)

    assert winner_result[0] != loser_result[0]
    assert winner_result[1] == loser_result[1] == "read committed"
    assert winner_result[2] == "confirmed"
    assert loser_result[2] is None
    assert loser_result[3] == 409
    assert wait_event == "transactionid" or wait_event.startswith("tuple")

    with owner_engine.connect() as connection:
        booking_status, ticket_status, ticket_count, payment_count = connection.execute(
            text("""
                SELECT
                    booking.status,
                    ticket.status,
                    COUNT(ticket.ticket_id),
                    (
                        SELECT COUNT(*)
                        FROM core.payments
                        WHERE booking_id = :booking_id
                          AND payment_type = 'payment'
                    )
                FROM core.bookings AS booking
                JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.booking_id = :booking_id
                GROUP BY booking.booking_id, booking.status, ticket.status
            """),
            {"booking_id": booking_id}
        ).one()
        audit_booking_confirmations, audit_ticket_issuances = connection.execute(
            text("""
                SELECT
                    COUNT(*) FILTER (
                        WHERE table_name = 'bookings'
                          AND operation = 'UPDATE'
                          AND old_data ->> 'status' = 'pending'
                          AND new_data ->> 'status' = 'confirmed'
                    ),
                    COUNT(*) FILTER (
                        WHERE table_name = 'tickets'
                          AND operation = 'UPDATE'
                          AND old_data ->> 'status' = 'booked'
                          AND new_data ->> 'status' = 'issued'
                    )
                FROM audit.audit_log
                WHERE new_data ->> 'booking_id' = :booking_id
            """),
            {"booking_id": str(booking_id)}
        ).one()

    assert (booking_status, ticket_status, ticket_count, payment_count) == (
        "confirmed", "issued", 1, 1
    )
    assert (audit_booking_confirmations, audit_ticket_issuances) == (1, 1)
    assert ticket_id > 0


def test_lost_update_is_reproduced_and_prevented(test_engine):
    with test_engine.begin() as connection:
        batch_id = connection.execute(
            text("""
                INSERT INTO staging.import_batches (source_name)
                VALUES (:source_name)
                RETURNING batch_id
            """),
            {"source_name": f"lost-update-{uuid4().hex}"}
        ).scalar_one()

    stale_read_barrier = Barrier(2, timeout=8)
    atomic_update_barrier = Barrier(2, timeout=8)

    def stale_increment(index: int):
        db = _session(test_engine, f"lost-update-stale-{index}")
        try:
            pid, isolation, old_value = db.execute(
                text("""
                    SELECT pg_backend_pid(),
                           current_setting('transaction_isolation'),
                           total_rows
                    FROM staging.import_batches
                    WHERE batch_id = :batch_id
                """),
                {"batch_id": batch_id}
            ).one()
            stale_read_barrier.wait()
            db.execute(
                text("""
                    UPDATE staging.import_batches
                    SET total_rows = :new_value
                    WHERE batch_id = :batch_id
                """),
                {"new_value": old_value + 1, "batch_id": batch_id}
            )
            db.commit()
            return pid, isolation, old_value
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def atomic_increment(index: int):
        db = _session(test_engine, f"lost-update-atomic-{index}")
        try:
            pid, isolation = db.execute(
                text("""
                    SELECT pg_backend_pid(),
                           current_setting('transaction_isolation')
                """)
            ).one()
            atomic_update_barrier.wait()
            db.execute(
                text("""
                    UPDATE staging.import_batches
                    SET total_rows = total_rows + 1
                    WHERE batch_id = :batch_id
                """),
                {"batch_id": batch_id}
            )
            db.commit()
            return pid, isolation
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        stale_results = list(executor.map(stale_increment, range(2)))
    assert stale_results[0][0] != stale_results[1][0]
    assert all(result[1] == "read committed" for result in stale_results)
    assert [result[2] for result in stale_results] == [0, 0]

    with test_engine.connect() as connection:
        stale_value = connection.execute(
            text("""
                SELECT total_rows
                FROM staging.import_batches
                WHERE batch_id = :batch_id
            """),
            {"batch_id": batch_id}
        ).scalar_one()
    assert stale_value == 1

    with ThreadPoolExecutor(max_workers=2) as executor:
        atomic_results = list(executor.map(atomic_increment, range(2)))
    assert atomic_results[0][0] != atomic_results[1][0]
    assert all(result[1] == "read committed" for result in atomic_results)

    with test_engine.connect() as connection:
        protected_value = connection.execute(
            text("""
                SELECT total_rows
                FROM staging.import_batches
                WHERE batch_id = :batch_id
            """),
            {"batch_id": batch_id}
        ).scalar_one()
    assert protected_value == 3


def test_booking_creation_and_rollback_are_atomic(test_engine, owner_engine):
    context = _seed_context(
        test_engine,
        users=2,
        passengers_per_user=2
    )
    successful_session = Session(bind=test_engine, autoflush=False, autocommit=False)
    try:
        success = create_booking(
            successful_session,
            BookingCreate(
                user_id=context["user_ids"][0],
                flight_id=context["flight_id"],
                fare_class_id=context["fare_class_id"],
                passenger_ids=context["passenger_ids"][0]
            )
        )
    finally:
        successful_session.close()

    with test_engine.connect() as connection:
        ticket_count, total_amount = connection.execute(
            text("""
                SELECT COUNT(*), booking.total_amount
                FROM core.bookings AS booking
                JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.booking_id = :booking_id
                GROUP BY booking.booking_id, booking.total_amount
            """),
            {"booking_id": success.booking_id}
        ).one()
    assert (ticket_count, total_amount) == (2, Decimal("200.00"))

    failing_user_id = context["user_ids"][1]
    failing_passengers = context["passenger_ids"][1]
    with owner_engine.connect() as connection:
        audit_before = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM audit.audit_log
                WHERE (
                    table_name = 'bookings'
                    AND new_data ->> 'user_id' = :user_id
                )
                OR (
                    table_name = 'tickets'
                    AND new_data ->> 'passenger_id' = ANY(:passenger_ids)
                )
            """),
            {
                "user_id": str(failing_user_id),
                "passenger_ids": [
                    str(passenger_id)
                    for passenger_id in failing_passengers
                ]
            }
        ).scalar_one()

    db = Session(bind=test_engine, autoflush=False, autocommit=False)
    original_execute = db.execute
    ticket_insert_count = 0

    def fail_second_ticket(statement, parameters=None, **kwargs):
        nonlocal ticket_insert_count
        if "INSERT INTO core.tickets" in str(statement):
            ticket_insert_count += 1
            if ticket_insert_count == 2:
                invalid_parameters = dict(parameters or {})
                invalid_parameters["price"] = Decimal("0")
                return original_execute(
                    statement,
                    invalid_parameters,
                    **kwargs
                )
        return original_execute(statement, parameters, **kwargs)

    db.execute = fail_second_ticket
    try:
        with pytest.raises(HTTPException) as error:
            create_booking(
                db,
                BookingCreate(
                    user_id=failing_user_id,
                    flight_id=context["flight_id"],
                    fare_class_id=context["fare_class_id"],
                    passenger_ids=failing_passengers
                )
            )
        assert error.value.status_code == 409
    finally:
        db.close()
    assert ticket_insert_count == 2

    with owner_engine.connect() as connection:
        booking_count, ticket_count, audit_after = connection.execute(
            text("""
                SELECT
                    (
                        SELECT COUNT(*)
                        FROM core.bookings
                        WHERE user_id = :user_id
                    ),
                    (
                        SELECT COUNT(*)
                        FROM core.tickets
                        WHERE passenger_id = ANY(:passenger_ids)
                    ),
                    (
                        SELECT COUNT(*)
                        FROM audit.audit_log
                        WHERE (
                            table_name = 'bookings'
                            AND new_data ->> 'user_id' = :user_id_text
                        )
                        OR (
                            table_name = 'tickets'
                            AND new_data ->> 'passenger_id' = ANY(:passenger_ids_text)
                        )
                    )
            """),
            {
                "user_id": failing_user_id,
                "passenger_ids": failing_passengers,
                "user_id_text": str(failing_user_id),
                "passenger_ids_text": [
                    str(passenger_id)
                    for passenger_id in failing_passengers
                ]
            }
        ).one()

    assert (booking_count, ticket_count, audit_after) == (0, 0, audit_before)


def test_pay_and_confirm_are_atomic_on_success_and_failure(test_engine, owner_engine):
    context = _seed_context(test_engine, users=2)
    successful_booking, _ = _create_pending_booking(test_engine, context, 0)
    successful_session = Session(bind=test_engine, autoflush=False, autocommit=False)
    try:
        result = pay_and_confirm_booking(successful_session, successful_booking)
    finally:
        successful_session.close()

    assert result.payment.status == "succeeded"
    assert result.booking.status == "confirmed"

    failed_booking, _ = _create_pending_booking(test_engine, context, 1)
    with owner_engine.begin() as connection:
        audit_before = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM audit.audit_log
                WHERE new_data ->> 'booking_id' = :booking_id
                   OR table_name = 'bookings'
                      AND new_data ->> 'booking_id' = :booking_id
            """),
            {"booking_id": str(failed_booking)}
        ).scalar_one()

    db = Session(bind=test_engine, autoflush=False, autocommit=False)
    original_execute = db.execute
    original_commit = db.commit
    all_stages_completed = False

    def fail_before_commit():
        nonlocal all_stages_completed
        booking_status, ticket_status, payment_count = original_execute(
            text("""
                SELECT
                    booking.status,
                    ticket.status,
                    (
                        SELECT COUNT(*)
                        FROM core.payments
                        WHERE booking_id = booking.booking_id
                          AND status = 'succeeded'
                    )
                FROM core.bookings AS booking
                JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.booking_id = :booking_id
            """),
            {"booking_id": failed_booking}
        ).one()
        all_stages_completed = (
            booking_status == "confirmed"
            and ticket_status == "issued"
            and payment_count == 1
        )
        original_execute(
            text("""
                INSERT INTO core.payments (
                    booking_id, payment_type, status, amount,
                    currency, external_reference, completed_at
                )
                VALUES (
                    :booking_id, 'payment', 'succeeded', 0,
                    'EUR', :reference, CURRENT_TIMESTAMP
                )
            """),
            {
                "booking_id": failed_booking,
                "reference": f"FAIL-{uuid4().hex}"
            }
        )
        original_commit()

    db.commit = fail_before_commit
    try:
        with pytest.raises(HTTPException) as error:
            pay_and_confirm_booking(db, failed_booking)
        assert error.value.status_code == 500
    finally:
        db.close()
    assert all_stages_completed

    with owner_engine.connect() as connection:
        booking_status, ticket_status, payment_count, audit_after = connection.execute(
            text("""
                SELECT
                    booking.status,
                    ticket.status,
                    (
                        SELECT COUNT(*)
                        FROM core.payments
                        WHERE booking_id = booking.booking_id
                    ),
                    (
                        SELECT COUNT(*)
                        FROM audit.audit_log
                        WHERE new_data ->> 'booking_id' = booking.booking_id::text
                           OR table_name = 'bookings'
                              AND new_data ->> 'booking_id' = booking.booking_id::text
                    )
                FROM core.bookings AS booking
                JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.booking_id = :booking_id
            """),
            {"booking_id": failed_booking}
        ).one()

    assert (booking_status, ticket_status, payment_count) == (
        "pending", "booked", 0
    )
    assert audit_after == audit_before


def test_pay_and_confirm_endpoint_success_and_repeat(
    test_engine,
    owner_engine,
    monkeypatch
):
    context = _seed_context(test_engine)
    booking_id, ticket_id = _create_pending_booking(test_engine, context)

    def override_get_db():
        db = Session(bind=test_engine, autoflush=False, autocommit=False)
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    with TestClient(app) as client:
        first_response = client.post(
            f"/api/bookings/{booking_id}/pay-and-confirm"
        )
        second_response = client.post(
            f"/api/bookings/{booking_id}/pay-and-confirm"
        )

    assert first_response.status_code == 201, first_response.text
    assert first_response.json()["payment"]["status"] == "succeeded"
    assert first_response.json()["booking"]["status"] == "confirmed"
    assert second_response.status_code == 409, second_response.text

    with owner_engine.connect() as connection:
        booking_status, ticket_status, payment_count = connection.execute(
            text("""
                SELECT
                    booking.status,
                    ticket.status,
                    (
                        SELECT COUNT(*)
                        FROM core.payments
                        WHERE booking_id = :booking_id
                          AND payment_type = 'payment'
                          AND status = 'succeeded'
                    )
                FROM core.bookings AS booking
                JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.booking_id = :booking_id
            """),
            {"booking_id": booking_id}
        ).one()
        booking_confirmations, ticket_issuances = connection.execute(
            text("""
                SELECT
                    (
                        SELECT COUNT(*)
                        FROM audit.audit_log
                        WHERE table_name = 'bookings'
                          AND record_id = :booking_id
                          AND operation = 'UPDATE'
                          AND old_data ->> 'status' = 'pending'
                          AND new_data ->> 'status' = 'confirmed'
                    ),
                    (
                        SELECT COUNT(*)
                        FROM audit.audit_log
                        WHERE table_name = 'tickets'
                          AND record_id = :ticket_id
                          AND operation = 'UPDATE'
                          AND old_data ->> 'status' = 'booked'
                          AND new_data ->> 'status' = 'issued'
                    )
            """),
            {"booking_id": booking_id, "ticket_id": ticket_id}
        ).one()

    assert (booking_status, ticket_status, payment_count) == (
        "confirmed", "issued", 1
    )
    assert (booking_confirmations, ticket_issuances) == (1, 1)


def test_pay_and_confirm_endpoint_rolls_back_before_commit(
    test_engine,
    owner_engine,
    monkeypatch
):
    context = _seed_context(test_engine)
    booking_id, ticket_id = _create_pending_booking(test_engine, context)

    with owner_engine.connect() as connection:
        audit_before = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM audit.audit_log
                WHERE (
                    table_name = 'bookings'
                    AND record_id = :booking_id
                )
                OR (
                    table_name = 'tickets'
                    AND new_data ->> 'booking_id' = :booking_id_text
                )
                OR (
                    table_name = 'payments'
                    AND new_data ->> 'booking_id' = :booking_id_text
                )
            """),
            {
                "booking_id": booking_id,
                "booking_id_text": str(booking_id)
            }
        ).scalar_one()

    class FailingCommitSession(Session):
        commit_attempts = 0
        completed_stages = False

        def commit(self):
            self.commit_attempts += 1
            booking_status, ticket_status, payment_count = self.execute(
                text("""
                    SELECT
                        booking.status,
                        ticket.status,
                        (
                            SELECT COUNT(*)
                            FROM core.payments
                            WHERE booking_id = :booking_id
                              AND status = 'succeeded'
                        )
                    FROM core.bookings AS booking
                    JOIN core.tickets AS ticket
                        ON ticket.booking_id = booking.booking_id
                    WHERE booking.booking_id = :booking_id
                """),
                {"booking_id": booking_id}
            ).one()
            self.completed_stages = (
                booking_status == "confirmed"
                and ticket_status == "issued"
                and payment_count == 1
            )
            self.execute(
                text("""
                    INSERT INTO core.payments (
                        booking_id, payment_type, status, amount,
                        currency, external_reference, completed_at
                    )
                    VALUES (
                        :booking_id, 'payment', 'succeeded', 0,
                        'EUR', :reference, CURRENT_TIMESTAMP
                    )
                """),
                {
                    "booking_id": booking_id,
                    "reference": f"FAIL-{uuid4().hex}"
                }
            )
            super().commit()

    created_sessions = []

    def override_get_db():
        db = FailingCommitSession(
            bind=test_engine,
            autoflush=False,
            autocommit=False
        )
        created_sessions.append(db)
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    with TestClient(app) as client:
        response = client.post(
            f"/api/bookings/{booking_id}/pay-and-confirm"
        )

    assert response.status_code == 500, response.text
    assert len(created_sessions) == 1
    assert created_sessions[0].completed_stages is True
    assert created_sessions[0].commit_attempts == 1

    with owner_engine.connect() as connection:
        booking_status, ticket_status, payment_count, audit_after = connection.execute(
            text("""
                SELECT
                    booking.status,
                    ticket.status,
                    (
                        SELECT COUNT(*)
                        FROM core.payments
                        WHERE booking_id = :booking_id
                    ),
                    (
                        SELECT COUNT(*)
                        FROM audit.audit_log
                        WHERE (
                            table_name = 'bookings'
                            AND record_id = booking.booking_id
                        )
                        OR (
                            table_name = 'tickets'
                            AND new_data ->> 'booking_id' = booking.booking_id::text
                        )
                        OR (
                            table_name = 'payments'
                            AND new_data ->> 'booking_id' = booking.booking_id::text
                        )
                    )
                FROM core.bookings AS booking
                JOIN core.tickets AS ticket
                    ON ticket.booking_id = booking.booking_id
                WHERE booking.booking_id = :booking_id
            """),
            {"booking_id": booking_id}
        ).one()

    assert (booking_status, ticket_status, payment_count) == (
        "pending", "booked", 0
    )
    assert audit_after == audit_before
