from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.airlines import AirlineResponse, AirlineListResponse


def get_airlines(
    db: Session,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0
) -> AirlineListResponse:
    filters = []
    params = {
        "limit": limit,
        "offset": offset
    }

    if search:
        filters.append("""
            (
                iata_code ILIKE :search
                OR icao_code ILIKE :search
                OR name ILIKE :search
                OR country ILIKE :search
            )
        """)
        params["search"] = f"%{search}%"

    where_clause = "WHERE " + " AND ".join(filters) if filters else ""

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.airlines
            {where_clause}
        """),
        params
    ).scalar_one()

    result = db.execute(
        text(f"""
            SELECT
                airline_id,
                iata_code,
                icao_code,
                name,
                country
            FROM core.airlines
            {where_clause}
            ORDER BY name
            LIMIT :limit OFFSET :offset
        """),
        params
    )

    items = [
        AirlineResponse(**row)
        for row in result.mappings().all()
    ]

    return AirlineListResponse(items=items, total=total)