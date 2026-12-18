
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException

from app.api.routes import bookings as bookings_routes


PAYMENT = {
    "payment_id": 1,
    "booking_id": 1,
    "payment_type": "payment",
    "status": "succeeded",
    "amount": Decimal("100.00"),
    "currency": "EUR",
    "external_reference": "SIM-TEST",
    "created_at": datetime.now(timezone.utc),
    "completed_at": datetime.now(timezone.utc),
}

BOOKING = {
    "booking_id": 1,
    "user_id": 1,
    "flight_id": 1,
    "fare_class_id": 1,
    "booking_reference": "TEST-BOOKING-001",
    "status": "confirmed",
    "total_amount": Decimal("100.00"),
    "currency": "EUR",
    "created_at": datetime.now(timezone.utc),
    "expires_at": datetime.now(timezone.utc),
}


def test_pay_booking(client, monkeypatch):
    monkeypatch.setattr(
        bookings_routes,
        "pay_booking",
        lambda *args, **kwargs: PAYMENT,
    )

    response = client.post("/api/bookings/1/pay")

    assert response.status_code == 201
    assert response.json()["booking_id"] == 1
    assert response.json()["status"] == "succeeded"
    assert response.json()["amount"] == "100.00"


def test_confirm_booking(client, monkeypatch):
    monkeypatch.setattr(
        bookings_routes,
        "confirm_booking",
        lambda *args, **kwargs: BOOKING,
    )

    response = client.post("/api/bookings/1/confirm")

    assert response.status_code == 200
    assert response.json()["booking_id"] == 1
    assert response.json()["status"] == "confirmed"


def test_pay_and_confirm_booking(client, monkeypatch):
    result = {
        "payment": PAYMENT,
        "booking": BOOKING
    }
    monkeypatch.setattr(
        bookings_routes,
        "pay_and_confirm_booking",
        lambda *args, **kwargs: result,
    )

    response = client.post("/api/bookings/1/pay-and-confirm")

    assert response.status_code == 201
    assert response.json()["payment"]["status"] == "succeeded"
    assert response.json()["booking"]["status"] == "confirmed"


def test_pay_missing_booking(client, monkeypatch):
    def pay(*args, **kwargs):
        raise HTTPException(status_code=404, detail="Booking not found")

    monkeypatch.setattr(bookings_routes, "pay_booking", pay)

    response = client.post("/api/bookings/999999/pay")

    assert response.status_code == 404


def test_confirm_unpaid_booking(client, monkeypatch):
    def confirm(*args, **kwargs):
        raise HTTPException(status_code=409, detail="Booking is not paid")

    monkeypatch.setattr(bookings_routes, "confirm_booking", confirm)

    response = client.post("/api/bookings/1/confirm")

    assert response.status_code == 409


def test_payment_confirmation_flow(client, monkeypatch):
    calls = []

    def pay(*args, **kwargs):
        calls.append("pay")
        return PAYMENT

    def confirm(*args, **kwargs):
        calls.append("confirm")
        return BOOKING

    monkeypatch.setattr(bookings_routes, "pay_booking", pay)
    monkeypatch.setattr(bookings_routes, "confirm_booking", confirm)

    payment_response = client.post("/api/bookings/1/pay")
    confirmation_response = client.post("/api/bookings/1/confirm")

    assert payment_response.status_code == 201
    assert confirmation_response.status_code == 200
    assert calls == ["pay", "confirm"]
    assert confirmation_response.json()["status"] == "confirmed"
