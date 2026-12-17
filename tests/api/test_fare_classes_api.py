
from decimal import Decimal

from app.api.routes import fare_classes as fare_classes_routes


FARE_CLASS = {
    "fare_class_id": 1,
    "flight_id": 10,
    "aircraft_id": 5,
    "cabin_id": 3,
    "fare_code": "ECON",
    "fare_name": "Economy",
    "price": Decimal("100.00"),
    "quota": 20,
}


def test_create_fare_class(client, monkeypatch):
    monkeypatch.setattr(
        fare_classes_routes,
        "create_fare_class",
        lambda *args, **kwargs: FARE_CLASS,
    )

    response = client.post(
        "/api/fare-classes",
        json={
            "flight_id": 10,
            "cabin_id": 3,
            "fare_code": "ECON",
            "fare_name": "Economy",
            "price": "100.00",
            "quota": 20,
        },
    )

    assert response.status_code == 201
    assert response.json()["fare_class_id"] == 1
    assert response.json()["fare_code"] == "ECON"


def test_list_fare_classes(client, monkeypatch):
    monkeypatch.setattr(
        fare_classes_routes,
        "list_fare_classes",
        lambda *args, **kwargs: {
            "items": [FARE_CLASS],
            "total": 1,
            "limit": 20,
            "offset": 0,
        },
    )

    response = client.get("/api/fare-classes")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1


def test_get_fare_class(client, monkeypatch):
    monkeypatch.setattr(
        fare_classes_routes,
        "get_fare_class",
        lambda *args, **kwargs: FARE_CLASS,
    )

    response = client.get("/api/fare-classes/1")

    assert response.status_code == 200
    assert response.json()["fare_class_id"] == 1


def test_update_fare_class(client, monkeypatch):
    updated = {**FARE_CLASS, "fare_name": "Business", "price": Decimal("250.00")}

    monkeypatch.setattr(
        fare_classes_routes,
        "update_fare_class",
        lambda *args, **kwargs: updated,
    )

    response = client.patch(
        "/api/fare-classes/1",
        json={"fare_name": "Business", "price": "250.00"},
    )

    assert response.status_code == 200
    assert response.json()["fare_name"] == "Business"


def test_delete_fare_class(client, monkeypatch):
    monkeypatch.setattr(
        fare_classes_routes,
        "delete_fare_class",
        lambda *args, **kwargs: None,
    )

    response = client.delete("/api/fare-classes/1")

    assert response.status_code == 204


def test_create_fare_class_rejects_negative_price(client):
    response = client.post(
        "/api/fare-classes",
        json={
            "flight_id": 10,
            "cabin_id": 3,
            "fare_code": "ECON",
            "fare_name": "Economy",
            "price": "-100.00",
            "quota": 20,
        },
    )

    assert response.status_code == 422


def test_create_fare_class_rejects_zero_quota(client):
    response = client.post(
        "/api/fare-classes",
        json={
            "flight_id": 10,
            "cabin_id": 3,
            "fare_code": "ECON",
            "fare_name": "Economy",
            "price": "100.00",
            "quota": 0,
        },
    )

    assert response.status_code == 422
