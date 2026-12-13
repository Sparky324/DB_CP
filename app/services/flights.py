from datetime import date
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.flights import FlightListItem, FlightListResponse


def get_flights(
    db: Session,
    departure_airport: str | None = None,
    arrival_airport: str | None = None,
    departure_date: date | None = None,
    status: str | None = None,
    sort_by: str = "departure",
    sort_order: str = "asc",
    limit: int = 20,
    offset: int = 0
) -> FlightListResponse:
    sort_columns = {
        "departure": "f.scheduled_departure",
        "arrival": "f.scheduled_arrival",
        "price": "min_price"
    }

    sort_column = sort_columns[sort_by]
    sort_direction = "DESC" if sort_order == "desc" else "ASC"

    filters = [
        "f.scheduled_departure >= CURRENT_TIMESTAMP"
    ]

    params = {
        "limit": limit,
        "offset": offset
    }

    if departure_airport:
        filters.append("departure_airport.iata_code = :departure_airport")
        params["departure_airport"] = departure_airport.upper()

    if arrival_airport:
        filters.append("arrival_airport.iata_code = :arrival_airport")
        params["arrival_airport"] = arrival_airport.upper()

    if departure_date:
        filters.append("f.scheduled_departure::date = :departure_date")
        params["departure_date"] = departure_date

    if status:
        filters.append("f.status = :status")
        params["status"] = status

    where_clause = " AND ".join(filters)

    query = text(f"""
        SELECT
            f.flight_id,
            f.flight_number,
            f.status,
            f.scheduled_departure,
            f.scheduled_arrival,
            a.name AS airline_name,
            departure_airport.iata_code AS departure_airport_code,
            departure_airport.name AS departure_airport_name,
            departure_airport.city AS departure_city,
            arrival_airport.iata_code AS arrival_airport_code,
            arrival_airport.name AS arrival_airport_name,
            arrival_airport.city AS arrival_city,
            MIN(fc.price) AS min_price
        FROM core.flights f
        JOIN core.airlines a
            ON a.airline_id = f.airline_id
        JOIN core.airports departure_airport
            ON departure_airport.airport_id = f.departure_airport_id
        JOIN core.airports arrival_airport
            ON arrival_airport.airport_id = f.arrival_airport_id
        LEFT JOIN core.fare_classes fc
            ON fc.flight_id = f.flight_id
        WHERE {where_clause}
        GROUP BY
            f.flight_id,
            f.flight_number,
            f.status,
            f.scheduled_departure,
            f.scheduled_arrival,
            a.name,
            departure_airport.iata_code,
            departure_airport.name,
            departure_airport.city,
            arrival_airport.iata_code,
            arrival_airport.name,
            arrival_airport.city
        ORDER BY {sort_column} {sort_direction}
        LIMIT :limit OFFSET :offset
    """)

    count_query = text(f"""
        SELECT COUNT(*)
        FROM core.flights f
        JOIN core.airports departure_airport
            ON departure_airport.airport_id = f.departure_airport_id
        JOIN core.airports arrival_airport
            ON arrival_airport.airport_id = f.arrival_airport_id
        WHERE {where_clause}
    """)

    total = db.execute(count_query, params).scalar_one()

    result = db.execute(query, params)

    items = [
        FlightListItem(**row)
        for row in result.mappings().all()
    ]

    return FlightListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset
    )
