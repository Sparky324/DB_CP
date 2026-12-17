from fastapi import HTTPException

from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.schemas.airlines import AirlineResponse, AirlineListResponse, AirlineCreate, AirlineUpdate


def get_airlines(
    db: Session,
    search: str | None = None,
    sort_by: str = "name",
    sort_order: str = "asc",
    limit: int = 100,
    offset: int = 0
) -> AirlineListResponse:
    sort_columns = {
        "name": "name",
        "country": "country",
        "iata_code": "iata_code",
        "icao_code": "icao_code"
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
            ORDER BY {sort_column} {sort_direction} NULLS LAST, airline_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    )

    items = [
        AirlineResponse(**row)
        for row in result.mappings().all()
    ]

    return AirlineListResponse(items=items, total=total)


def create_airline(db, payload: AirlineCreate):
    try:
        result = db.execute(
            text("""
                INSERT INTO core.airlines (
                    iata_code, icao_code, name, country
                )
                VALUES (
                    :iata_code, :icao_code, :name, :country
                )
                RETURNING *
            """),
            payload.model_dump()
        ).mappings().one()

        db.commit()
        return dict(result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Airline code already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def get_airline(db, airline_id: int):
    result = db.execute(
        text("SELECT * FROM core.airlines WHERE airline_id = :airline_id"),
        {"airline_id": airline_id}
    ).mappings().first()

    if result is None:
        raise HTTPException(status_code=404, detail="Airline not found")

    return dict(result)


def update_airline(db, airline_id: int, payload: AirlineUpdate):
    data = payload.model_dump(exclude_unset=True)

    if not data:
        raise HTTPException(status_code=400, detail="No fields to update")

    get_airline(db, airline_id)

    assignments = ", ".join(f"{key} = :{key}" for key in data)

    try:
        result = db.execute(
            text(f"""
                UPDATE core.airlines
                SET {assignments}
                WHERE airline_id = :airline_id
                RETURNING *
            """),
            {**data, "airline_id": airline_id}
        ).mappings().one()

        db.commit()
        return dict(result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Airline code already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def delete_airline(db, airline_id: int):
    try:
        result = db.execute(
            text("""
                DELETE FROM core.airlines
                WHERE airline_id = :airline_id
                RETURNING airline_id
            """),
            {"airline_id": airline_id}
        ).scalar_one_or_none()

        if result is None:
            raise HTTPException(status_code=404, detail="Airline not found")

        db.commit()
        return {"message": "Airline deleted"}

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Airline is referenced by other records")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")