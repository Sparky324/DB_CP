import random
import string
import uuid
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


def _random_letters(count: int) -> str:
    return "".join(random.choices(string.ascii_uppercase, k=count))


def create_user(client: TestClient) -> dict:
    payload = {
        "email": f"{uuid.uuid4()}@example.com",
        "password": "secret123",
        "full_name": "Test User"
    }
    response = client.post("/api/users", json=payload)
    assert response.status_code == 201
    return response.json()


def create_passenger(
    client: TestClient,
    user_id: int,
    document_number: str | None = None
) -> dict:
    payload = {
        "user_id": user_id,
        "first_name": "Ivan",
        "last_name": "Petrov",
        "birth_date": "1995-05-10",
        "document_type": "passport",
        "document_number": document_number or uuid.uuid4().hex[:10],
        "issuing_country": "Germany"
    }
    response = client.post("/api/passengers", json=payload)
    assert response.status_code == 201
    return response.json()


def seed_flight(db_session, quota: int = 10) -> dict:
    for _ in range(5):
        try:
            airline_id = db_session.execute(
                text("""
                    INSERT INTO core.airlines (iata_code, icao_code, name, country)
                    VALUES (:iata, :icao, 'Test Airline', 'Germany')
                    RETURNING airline_id
                """),
                {"iata": _random_letters(2), "icao": _random_letters(3)}
            ).scalar_one()

            departure_id = db_session.execute(
                text("""
                    INSERT INTO core.airports
                        (iata_code, name, city, country, timezone)
                    VALUES (:iata, 'Test Departure', 'Berlin', 'Germany', 'Europe/Berlin')
                    RETURNING airport_id
                """),
                {"iata": _random_letters(3)}
            ).scalar_one()

            arrival_id = db_session.execute(
                text("""
                    INSERT INTO core.airports
                        (iata_code, name, city, country, timezone)
                    VALUES (:iata, 'Test Arrival', 'Munich', 'Germany', 'Europe/Berlin')
                    RETURNING airport_id
                """),
                {"iata": _random_letters(3)}
            ).scalar_one()

            aircraft_type_id = db_session.execute(
                text("""
                    INSERT INTO core.aircraft_types (manufacturer, model)
                    VALUES ('Test Manufacturer', :model)
                    RETURNING aircraft_type_id
                """),
                {"model": f"M-{uuid.uuid4().hex[:8]}"}
            ).scalar_one()

            aircraft_id = db_session.execute(
                text("""
                    INSERT INTO core.aircraft
                        (airline_id, aircraft_type_id, registration)
                    VALUES (:airline_id, :aircraft_type_id, :registration)
                    RETURNING aircraft_id
                """),
                {
                    "airline_id": airline_id,
                    "aircraft_type_id": aircraft_type_id,
                    "registration": f"T-{uuid.uuid4().hex[:10]}"
                }
            ).scalar_one()

            cabin_id = db_session.execute(
                text("""
                    INSERT INTO core.cabins
                        (aircraft_id, cabin_code, cabin_name, seat_count)
                    VALUES (:aircraft_id, 'Y', 'Economy', 180)
                    RETURNING cabin_id
                """),
                {"aircraft_id": aircraft_id}
            ).scalar_one()

            flight_id = db_session.execute(
                text("""
                    INSERT INTO core.flights
                        (airline_id, aircraft_id, flight_number,
                         departure_airport_id, arrival_airport_id,
                         scheduled_departure, scheduled_arrival, status)
                    VALUES
                        (:airline_id, :aircraft_id, :flight_number,
                         :departure_id, :arrival_id,
                         CURRENT_TIMESTAMP + INTERVAL '7 days',
                         CURRENT_TIMESTAMP + INTERVAL '7 days 2 hours',
                         'scheduled')
                    RETURNING flight_id
                """),
                {
                    "airline_id": airline_id,
                    "aircraft_id": aircraft_id,
                    "flight_number": f"T{random.randint(100, 999)}",
                    "departure_id": departure_id,
                    "arrival_id": arrival_id
                }
            ).scalar_one()

            fare_class_id = db_session.execute(
                text("""
                    INSERT INTO core.fare_classes
                        (flight_id, aircraft_id, cabin_id,
                         fare_code, fare_name, price, quota)
                    VALUES
                        (:flight_id, :aircraft_id, :cabin_id,
                         'ECON', 'Economy', :price, :quota)
                    RETURNING fare_class_id
                """),
                {
                    "flight_id": flight_id,
                    "aircraft_id": aircraft_id,
                    "cabin_id": cabin_id,
                    "price": Decimal("100.00"),
                    "quota": quota
                }
            ).scalar_one()

            db_session.commit()
            return {"flight_id": flight_id, "fare_class_id": fare_class_id}
        except IntegrityError:
            db_session.rollback()

    raise RuntimeError("Не удалось подготовить тестовый рейс")


def create_booking(client: TestClient, flight: dict, user_id: int, passenger_ids: list) -> dict:
    response = client.post(
        "/api/bookings",
        json={
            "user_id": user_id,
            "flight_id": flight["flight_id"],
            "fare_class_id": flight["fare_class_id"],
            "passenger_ids": passenger_ids
        }
    )
    assert response.status_code == 201
    return response.json()


def test_register_user(client: TestClient):
    data = create_user(client)
    assert "user_id" in data
    assert data["email"].endswith("@example.com")
    assert data["status"] == "active"
    assert "created_at" in data
    assert "password" not in data
    assert "password_hash" not in data


def test_register_duplicate_email(client: TestClient):
    payload = {
        "email": f"{uuid.uuid4()}@example.com",
        "password": "secret123",
        "full_name": "Test User"
    }
    assert client.post("/api/users", json=payload).status_code == 201
    assert client.post("/api/users", json=payload).status_code == 409


def test_register_invalid_payload(client: TestClient):
    response = client.post(
        "/api/users",
        json={"email": "not-an-email", "password": "secret123", "full_name": "Test User"}
    )
    assert response.status_code == 422
    response = client.post(
        "/api/users",
        json={"email": f"{uuid.uuid4()}@example.com", "password": "123", "full_name": "Test User"}
    )
    assert response.status_code == 422


def test_get_user(client: TestClient):
    user = create_user(client)
    response = client.get(f"/api/users/{user['user_id']}")
    assert response.status_code == 200
    assert response.json()["user_id"] == user["user_id"]


def test_get_missing_user(client: TestClient):
    assert client.get("/api/users/999999999").status_code == 404


def test_passenger_crud(client: TestClient):
    user = create_user(client)
    passenger = create_passenger(client, user["user_id"])

    response = client.get("/api/passengers", params={"user_id": user["user_id"]})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1
    assert any(item["passenger_id"] == passenger["passenger_id"] for item in data["items"])

    response = client.get(f"/api/passengers/{passenger['passenger_id']}")
    assert response.status_code == 200
    assert response.json()["last_name"] == "Petrov"

    response = client.put(
        f"/api/passengers/{passenger['passenger_id']}",
        json={"last_name": "Sidorov"}
    )
    assert response.status_code == 200
    assert response.json()["last_name"] == "Sidorov"

    response = client.delete(f"/api/passengers/{passenger['passenger_id']}")
    assert response.status_code == 204

    response = client.get(f"/api/passengers/{passenger['passenger_id']}")
    assert response.status_code == 404


def test_passenger_duplicate_document(client: TestClient):
    user = create_user(client)
    document_number = uuid.uuid4().hex[:10]
    create_passenger(client, user["user_id"], document_number)
    response = client.post(
        "/api/passengers",
        json={
            "user_id": user["user_id"],
            "first_name": "Ivan",
            "last_name": "Petrov",
            "birth_date": "1995-05-10",
            "document_type": "passport",
            "document_number": document_number,
            "issuing_country": "Germany"
        }
    )
    assert response.status_code == 409


def test_passenger_invalid_birth_date(client: TestClient):
    user = create_user(client)
    response = client.post(
        "/api/passengers",
        json={
            "user_id": user["user_id"],
            "first_name": "Ivan",
            "last_name": "Petrov",
            "birth_date": "2999-01-01",
            "document_type": "passport",
            "document_number": uuid.uuid4().hex[:10],
            "issuing_country": "Germany"
        }
    )
    assert response.status_code == 422


def test_passenger_missing_user(client: TestClient):
    response = client.post(
        "/api/passengers",
        json={
            "user_id": 999999999,
            "first_name": "Ivan",
            "last_name": "Petrov",
            "birth_date": "1995-05-10",
            "document_type": "passport",
            "document_number": uuid.uuid4().hex[:10],
            "issuing_country": "Germany"
        }
    )
    assert response.status_code == 404


def test_create_booking_and_tickets(client: TestClient, db_session):
    flight = seed_flight(db_session)
    user = create_user(client)
    passenger = create_passenger(client, user["user_id"])
    booking = create_booking(client, flight, user["user_id"], [passenger["passenger_id"]])
    assert booking["status"] == "pending"
    assert len(booking["booking_reference"]) == 6
    assert float(booking["total_amount"]) == 100.0

    response = client.get(f"/api/bookings/{booking['booking_id']}")
    assert response.status_code == 200
    detail = response.json()
    assert len(detail["tickets"]) == 1
    assert detail["tickets"][0]["passenger_id"] == passenger["passenger_id"]
    assert float(detail["tickets"][0]["price"]) == 100.0

    response = client.get(f"/api/bookings/{booking['booking_id']}/tickets")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["status"] == "booked"


def test_list_bookings(client: TestClient, db_session):
    flight = seed_flight(db_session)
    user = create_user(client)
    passenger = create_passenger(client, user["user_id"])
    create_booking(client, flight, user["user_id"], [passenger["passenger_id"]])

    response = client.get("/api/bookings", params={"user_id": user["user_id"]})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["limit"] == 20
    assert data["offset"] == 0
    assert "booking_reference" in data["items"][0]

    response = client.get(
        "/api/bookings",
        params={"user_id": user["user_id"], "limit": 0}
    )
    assert response.status_code == 422


def test_cancel_booking(client: TestClient, db_session):
    flight = seed_flight(db_session)
    user = create_user(client)
    passenger = create_passenger(client, user["user_id"])
    booking = create_booking(client, flight, user["user_id"], [passenger["passenger_id"]])

    response = client.post(f"/api/bookings/{booking['booking_id']}/cancel")
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    detail = client.get(f"/api/bookings/{booking['booking_id']}").json()
    assert all(ticket["status"] == "cancelled" for ticket in detail["tickets"])

    response = client.post(f"/api/bookings/{booking['booking_id']}/cancel")
    assert response.status_code == 409


def test_booking_quota_conflict(client: TestClient, db_session):
    flight = seed_flight(db_session, quota=1)
    user = create_user(client)
    first = create_passenger(client, user["user_id"])
    second = create_passenger(client, user["user_id"])
    response = client.post(
        "/api/bookings",
        json={
            "user_id": user["user_id"],
            "flight_id": flight["flight_id"],
            "fare_class_id": flight["fare_class_id"],
            "passenger_ids": [first["passenger_id"], second["passenger_id"]]
        }
    )
    assert response.status_code == 409


def test_booking_foreign_passenger(client: TestClient, db_session):
    flight = seed_flight(db_session)
    owner = create_user(client)
    other = create_user(client)
    passenger = create_passenger(client, other["user_id"])
    response = client.post(
        "/api/bookings",
        json={
            "user_id": owner["user_id"],
            "flight_id": flight["flight_id"],
            "fare_class_id": flight["fare_class_id"],
            "passenger_ids": [passenger["passenger_id"]]
        }
    )
    assert response.status_code == 404


def test_booking_missing_flight(client: TestClient):
    user = create_user(client)
    passenger = create_passenger(client, user["user_id"])
    response = client.post(
        "/api/bookings",
        json={
            "user_id": user["user_id"],
            "flight_id": 999999999,
            "fare_class_id": 999999999,
            "passenger_ids": [passenger["passenger_id"]]
        }
    )
    assert response.status_code == 404


def test_booking_invalid_payload(client: TestClient):
    response = client.post(
        "/api/bookings",
        json={"user_id": 1, "flight_id": 1, "fare_class_id": 1, "passenger_ids": []}
    )
    assert response.status_code == 422
    response = client.post(
        "/api/bookings",
        json={"user_id": 1, "flight_id": 1, "fare_class_id": 1, "passenger_ids": [1, 1]}
    )
    assert response.status_code == 422


def test_missing_booking(client: TestClient):
    assert client.get("/api/bookings/999999999").status_code == 404
    assert client.post("/api/bookings/999999999/cancel").status_code == 404
    assert client.get("/api/bookings/999999999/tickets").status_code == 404


def test_delete_passenger_with_ticket(client: TestClient, db_session):
    flight = seed_flight(db_session)
    user = create_user(client)
    passenger = create_passenger(client, user["user_id"])
    create_booking(client, flight, user["user_id"], [passenger["passenger_id"]])
    response = client.delete(f"/api/passengers/{passenger['passenger_id']}")
    assert response.status_code == 409
