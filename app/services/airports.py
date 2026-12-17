from fastapi import HTTPException

from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.schemas.airports import AirportResponse, AirportListResponse, AirportCreate, AirportUpdate


def get_airports(
    db: Session,
    search: str | None = None,
    sort_by: str = "name",
    sort_order: str = "asc",
    limit: int = 100,
    offset: int = 0
) -> AirportListResponse:
    sort_columns = {
        "name": "name",
        "city": "city",
        "country": "country",
        "iata_code": "iata_code"
    }
    sort_column = sort_columns[sort_by]
    sort_direction = "DESC" if sort_order == "desc" else "ASC"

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
            ORDER BY {sort_column} {sort_direction} NULLS LAST, airport_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    )

    items = [
        AirportResponse(**row)
        for row in result.mappings().all()
    ]

    return AirportListResponse(items=items, total=total)


def create_airport(db, payload: AirportCreate):
    try:
        result = db.execute(
            text("""
                INSERT INTO core.airports (
                    iata_code, icao_code, name, city, country, timezone
                )
                VALUES (
                    :iata_code, :icao_code, :name, :city, :country, :timezone
                )
                RETURNING *
            """),
            payload.model_dump()
        ).mappings().one()

        db.commit()
        return dict(result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Airport code already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def get_airport(db, airport_id: int):
    result = db.execute(
        text("SELECT * FROM core.airports WHERE airport_id = :airport_id"),
        {"airport_id": airport_id}
    ).mappings().first()

    if result is None:
        raise HTTPException(status_code=404, detail="Airport not found")

    return dict(result)


def update_airport(db, airport_id: int, payload: AirportUpdate):
    data = payload.model_dump(exclude_unset=True)

    if not data:
        raise HTTPException(status_code=400, detail="No fields to update")

    get_airport(db, airport_id)

    assignments = ", ".join(f"{key} = :{key}" for key in data)

    try:
        result = db.execute(
            text(f"""
                UPDATE core.airports
                SET {assignments}
                WHERE airport_id = :airport_id
                RETURNING *
            """),
            {**data, "airport_id": airport_id}
        ).mappings().one()

        db.commit()
        return dict(result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Airport code already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def delete_airport(db, airport_id: int):
    try:
        result = db.execute(
            text("""
                DELETE FROM core.airports
                WHERE airport_id = :airport_id
                RETURNING airport_id
            """),
            {"airport_id": airport_id}
        ).scalar_one_or_none()

        if result is None:
            raise HTTPException(status_code=404, detail="Airport not found")

        db.commit()
        return {"message": "Airport deleted"}

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Airport is referenced by flights")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")
