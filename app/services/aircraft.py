from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.schemas.aircraft import AircraftCreate, AircraftUpdate


def create_aircraft(db, payload: AircraftCreate):
    try:
        result = db.execute(
            text("""
                INSERT INTO core.aircraft (
                    airline_id,
                    aircraft_type_id,
                    registration,
                    manufacture_year,
                    status
                )
                VALUES (
                    :airline_id,
                    :aircraft_type_id,
                    :registration,
                    :manufacture_year,
                    :status
                )
                RETURNING *
            """),
            payload.model_dump()
        ).mappings().one()

        db.commit()
        return dict(result)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Invalid references or duplicate registration")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def get_aircraft(db, aircraft_id: int):
    result = db.execute(
        text("SELECT * FROM core.aircraft WHERE aircraft_id = :id"),
        {"id": aircraft_id}
    ).mappings().first()

    if not result:
        raise HTTPException(status_code=404, detail="Aircraft not found")

    return dict(result)


def list_aircraft(
    db,
    limit: int,
    offset: int,
    airline_id: int | None,
    search: str | None = None,
    sort_by: str = "aircraft_id",
    sort_order: str = "asc"
):
    sort_columns = {
        "aircraft_id": "aircraft_id",
        "registration": "registration",
        "manufacture_year": "manufacture_year",
        "status": "status"
    }

    sort_column = sort_columns[sort_by]
    sort_direction = "DESC" if sort_order == "desc" else "ASC"

    filters = ["(:airline_id IS NULL OR airline_id = :airline_id)"]
    params = {
        "airline_id": airline_id,
        "limit": limit,
        "offset": offset
    }

    if search:
        filters.append("registration ILIKE :search")
        params["search"] = f"%{search}%"

    where_clause = " AND ".join(filters)

    items = db.execute(
        text(f"""
            SELECT *
            FROM core.aircraft
            WHERE {where_clause}
            ORDER BY {sort_column} {sort_direction} NULLS LAST, aircraft_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.aircraft
            WHERE {where_clause}
        """),
        params
    ).scalar_one()

    return {
        "items": [dict(item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset
    }


def update_aircraft(db, aircraft_id: int, payload: AircraftUpdate):
    get_aircraft(db, aircraft_id)

    values = payload.model_dump(exclude_unset=True)

    if not values:
        raise HTTPException(status_code=422, detail="No fields to update")

    try:
        result = db.execute(
            text("""
                UPDATE core.aircraft
                SET airline_id = COALESCE(:airline_id, airline_id),
                    aircraft_type_id = COALESCE(:aircraft_type_id, aircraft_type_id),
                    registration = COALESCE(:registration, registration),
                    manufacture_year = CASE
                        WHEN :year_set THEN :manufacture_year
                        ELSE manufacture_year
                    END,
                    status = COALESCE(:status, status)
                WHERE aircraft_id = :id
                RETURNING *
            """),
            {
                "id": aircraft_id,
                "airline_id": values.get("airline_id"),
                "aircraft_type_id": values.get("aircraft_type_id"),
                "registration": values.get("registration"),
                "manufacture_year": values.get("manufacture_year"),
                "year_set": "manufacture_year" in values,
                "status": values.get("status")
            }
        ).mappings().one()

        db.commit()
        return dict(result)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Invalid references or duplicate registration")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def delete_aircraft(db, aircraft_id: int):
    get_aircraft(db, aircraft_id)

    try:
        db.execute(
            text("DELETE FROM core.aircraft WHERE aircraft_id = :id"),
            {"id": aircraft_id}
        )
        db.commit()
        return {"message": "Aircraft deleted"}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aircraft is used by flights or cabins")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")
