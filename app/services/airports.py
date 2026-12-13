from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.airports import AirportResponse, AirportListResponse


def get_airports(
    db: Session,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0
) -> AirportListResponse:
    filters = []
    params = {
        "limit": limit,
        "offset": offset
    }

    if search:
        filters.append("""
            (
                iata_code ILIKE :search
                OR name ILIKE :search
                OR city ILIKE :search
                OR country ILIKE :search
            )
        """)
        params["search"] = f"%{search}%"

    where_clause = "WHERE " + " AND ".join(filters) if filters else ""

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.airports
            {where_clause}
        """),
        params
    ).scalar_one()

    result = db.execute(
        text(f"""
            SELECT
                airport_id,
                iata_code,
                icao_code,
                name,
                city,
                country,
                timezone
            FROM core.airports
            {where_clause}
            ORDER BY name
            LIMIT :limit OFFSET :offset
        """),
        params
    )

    items = [
        AirportResponse(**row)
        for row in result.mappings().all()
    ]

    return AirportListResponse(items=items, total=total)
