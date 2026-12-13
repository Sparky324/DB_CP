from fastapi.testclient import TestClient


def test_health(client: TestClient):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_health(client: TestClient):
    response = client.get("/health/db")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "connected"
    }


def test_list_airlines(client: TestClient):
    response = client.get("/api/airlines")

    assert response.status_code == 200

    data = response.json()

    assert "items" in data
    assert "total" in data
    assert isinstance(data["items"], list)
    assert isinstance(data["total"], int)

    if data["items"]:
        airline = data["items"][0]

        assert "airline_id" in airline
        assert "iata_code" in airline
        assert "icao_code" in airline
        assert "name" in airline
        assert "country" in airline


def test_search_airlines(client: TestClient):
    response = client.get(
        "/api/airlines",
        params={"search": "__no_such_airline__"}
    )

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0


def test_list_airports(client: TestClient):
    response = client.get("/api/airports")

    assert response.status_code == 200

    data = response.json()

    assert "items" in data
    assert "total" in data
    assert isinstance(data["items"], list)
    assert isinstance(data["total"], int)

    if data["items"]:
        airport = data["items"][0]

        assert "airport_id" in airport
        assert "iata_code" in airport
        assert "icao_code" in airport
        assert "name" in airport
        assert "city" in airport
        assert "country" in airport
        assert "timezone" in airport


def test_search_airports(client: TestClient):
    response = client.get(
        "/api/airports",
        params={"search": "__no_such_airport__"}
    )

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0


def test_list_flights(client: TestClient):
    response = client.get("/api/flights")

    assert response.status_code == 200

    data = response.json()

    assert "items" in data
    assert "total" in data
    assert "limit" in data
    assert "offset" in data

    assert isinstance(data["items"], list)
    assert isinstance(data["total"], int)
    assert data["limit"] == 20
    assert data["offset"] == 0

    if data["items"]:
        flight = data["items"][0]

        expected_fields = {
            "flight_id",
            "flight_number",
            "status",
            "scheduled_departure",
            "scheduled_arrival",
            "airline_name",
            "departure_airport_code",
            "departure_airport_name",
            "departure_city",
            "arrival_airport_code",
            "arrival_airport_name",
            "arrival_city",
            "min_price"
        }

        assert expected_fields.issubset(flight.keys())


def test_flight_filters_and_pagination(client: TestClient):
    response = client.get(
        "/api/flights",
        params={
            "departure_airport": "ZZZ",
            "arrival_airport": "YYY",
            "sort_by": "departure",
            "sort_order": "desc",
            "limit": 5,
            "offset": 0
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["items"] == []
    assert data["total"] == 0
    assert data["limit"] == 5
    assert data["offset"] == 0


def test_invalid_flight_parameters(client: TestClient):
    response = client.get(
        "/api/flights",
        params={"limit": 0}
    )

    assert response.status_code == 422

    response = client.get(
        "/api/flights",
        params={"sort_by": "unknown"}
    )

    assert response.status_code == 422

    response = client.get(
        "/api/flights",
        params={"status": "unknown"}
    )

    assert response.status_code == 422


def test_invalid_airport_parameters(client: TestClient):
    response = client.get(
        "/api/airports",
        params={"limit": 0}
    )

    assert response.status_code == 422


def test_invalid_airline_parameters(client: TestClient):
    response = client.get(
        "/api/airlines",
        params={"limit": 0}
    )

    assert response.status_code == 422