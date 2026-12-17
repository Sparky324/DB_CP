from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.db import get_db
from app.main import app
from fastapi.testclient import TestClient


def test_full_booking_flow(client):
    suffix = uuid4().hex[:8].upper()
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    iata_code = "".join(letters[int(c, 16) % 26] for c in suffix[:2])
    icao_code = "".join(letters[int(c, 16) % 26] for c in suffix[:3])
    departure_iata = "".join(letters[(int(c, 16) + 3) % 26] for c in suffix[:3])
    departure_icao = "".join(letters[(int(c, 16) + 5) % 26] for c in suffix[:4])
    arrival_iata = "".join(letters[(int(c, 16) + 8) % 26] for c in suffix[:3])
    arrival_icao = "".join(letters[(int(c, 16) + 11) % 26] for c in suffix[:4])

    airline_response = client.post(
        "/api/airlines",
        json={
            "name": f"Test Airline {suffix}",
            "iata_code": iata_code,
            "icao_code": icao_code,
            "country": "Germany"
        }
    )
    assert airline_response.status_code == 201, airline_response.text
    airline_id = airline_response.json()["airline_id"]

    departure_response = client.post(
        "/api/airports",
        json={
            "iata_code": departure_iata,
            "icao_code": departure_icao,
            "name": f"Departure {suffix}",
            "city": "Berlin",
            "country": "Germany",
            "timezone": "Europe/Berlin"
        }
    )
    assert departure_response.status_code == 201, departure_response.text
    departure_id = departure_response.json()["airport_id"]

    arrival_response = client.post(
        "/api/airports",
        json={
            "iata_code": arrival_iata,
            "icao_code": arrival_icao,
            "name": f"Arrival {suffix}",
            "city": "Paris",
            "country": "France",
            "timezone": "Europe/Paris"
        }
    )
    assert arrival_response.status_code == 201, arrival_response.text
    arrival_id = arrival_response.json()["airport_id"]

    aircraft_type_response = client.post(
        "/api/aircraft-types",
        json={
            "manufacturer": "Airbus",
            "model": f"A320-{suffix}",
            "description": "Integration test aircraft"
        }
    )
    assert aircraft_type_response.status_code == 201, aircraft_type_response.text
    aircraft_type_id = aircraft_type_response.json()["aircraft_type_id"]

    aircraft_response = client.post(
        "/api/aircraft",
        json={
            "airline_id": airline_id,
            "aircraft_type_id": aircraft_type_id,
            "registration": f"D-{suffix}",
            "manufacture_year": 2020,
            "status": "active"
        }
    )
    assert aircraft_response.status_code == 201, aircraft_response.text
    aircraft_id = aircraft_response.json()["aircraft_id"]

    cabin_response = client.post(
        "/api/cabins",
        json={
            "aircraft_id": aircraft_id,
            "cabin_code": "Y",
            "cabin_name": "Economy",
            "seat_count": 20
        }
    )
    assert cabin_response.status_code == 201, cabin_response.text
    cabin_id = cabin_response.json()["cabin_id"]

    departure = datetime.now(timezone.utc) + timedelta(days=7)
    arrival = departure + timedelta(hours=2)

    flight_response = client.post(
        "/api/flights",
        json={
            "airline_id": airline_id,
            "aircraft_id": aircraft_id,
            "flight_number": f"IN{suffix[:4]}",
            "departure_airport_id": departure_id,
            "arrival_airport_id": arrival_id,
            "scheduled_departure": departure.isoformat(),
            "scheduled_arrival": arrival.isoformat(),
            "status": "scheduled"
        }
    )
    assert flight_response.status_code == 201, flight_response.text
    flight_id = flight_response.json()["flight_id"]

    fare_response = client.post(
        "/api/fare-classes",
        json={
            "flight_id": flight_id,
            "cabin_id": cabin_id,
            "fare_code": "ECON",
            "fare_name": "Economy",
            "price": "100.00",
            "quota": 20
        }
    )
    assert fare_response.status_code == 201, fare_response.text
    fare_class_id = fare_response.json()["fare_class_id"]

    user_response = client.post(
        "/api/users",
        json={
            "email": f"test-{suffix.lower()}@example.com",
            "password": "test-password-123",
            "full_name": "Integration Test"
        }
    )
    assert user_response.status_code == 201, user_response.text
    user_id = user_response.json()["user_id"]

    passenger_response = client.post(
        "/api/passengers",
        json={
            "user_id": user_id,
            "first_name": "Test",
            "last_name": "Passenger",
            "birth_date": "1990-05-10",
            "document_type": "passport",
            "document_number": suffix,
            "issuing_country": "Germany"
        }
    )
    assert passenger_response.status_code == 201, passenger_response.text
    passenger_id = passenger_response.json()["passenger_id"]

    booking_response = client.post(
        "/api/bookings",
        json={
            "user_id": user_id,
            "flight_id": flight_id,
            "fare_class_id": fare_class_id,
            "passenger_ids": [passenger_id]
        }
    )
    assert booking_response.status_code == 201, booking_response.text
    booking_id = booking_response.json()["booking_id"]
    assert booking_response.json()["status"] == "pending"

    payment_response = client.post(
        f"/api/bookings/{booking_id}/pay"
    )
    assert payment_response.status_code == 201, payment_response.text
    assert payment_response.json()["status"] == "succeeded"

    confirmation_response = client.post(
        f"/api/bookings/{booking_id}/confirm"
    )
    assert confirmation_response.status_code == 200, confirmation_response.text
    assert confirmation_response.json()["status"] == "confirmed"

    detail_response = client.get(f"/api/bookings/{booking_id}")
    assert detail_response.status_code == 200, detail_response.text
    assert detail_response.json()["status"] == "confirmed"

    tickets_response = client.get(
        f"/api/bookings/{booking_id}/tickets"
    )
    assert tickets_response.status_code == 200, tickets_response.text
    assert len(tickets_response.json()["items"]) == 1
    assert tickets_response.json()["items"][0]["status"] == "issued"
