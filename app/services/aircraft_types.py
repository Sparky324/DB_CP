from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.schemas.aircraft_types import AircraftTypeCreate, AircraftTypeUpdate


def create_aircraft_type(db, payload: AircraftTypeCreate):
    try:
        result = db.execute(
            text("""
                INSERT INTO core.aircraft_types (manufacturer, model, description)
                VALUES (:manufacturer, :model, :description)
                RETURNING *
            """),
            payload.model_dump()
        ).mappings().one()
        db.commit()
        return dict(result)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aircraft type already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def get_aircraft_type(db, aircraft_type_id: int):
    result = db.execute(
        text("SELECT * FROM core.aircraft_types WHERE aircraft_type_id = :id"),
        {"id": aircraft_type_id}
    ).mappings().first()

    if not result:
        raise HTTPException(status_code=404, detail="Aircraft type not found")

    return dict(result)


def list_aircraft_types(
    db,
    limit: int,
    offset: int,
    search: str | None = None,
    sort_by: str = "aircraft_type_id",
    sort_order: str = "asc"
):
    sort_columns = {
        "aircraft_type_id": "aircraft_type_id",
        "manufacturer": "manufacturer",
        "model": "model"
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
                manufacturer ILIKE :search
                OR model ILIKE :search
                OR description ILIKE :search
            )
        """)
        params["search"] = f"%{search}%"

    where_clause = "WHERE " + " AND ".join(filters) if filters else ""

    items = db.execute(
        text(f"""
            SELECT *
            FROM core.aircraft_types
            {where_clause}
            ORDER BY {sort_column} {sort_direction} NULLS LAST, aircraft_type_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.aircraft_types
            {where_clause}
        """),
        params
    ).scalar_one()

    return {
        "items": [dict(item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset
    }


def update_aircraft_type(db, aircraft_type_id: int, payload: AircraftTypeUpdate):
    get_aircraft_type(db, aircraft_type_id)

    values = payload.model_dump(exclude_unset=True)

    if not values:
        raise HTTPException(status_code=422, detail="No fields to update")

    try:
        result = db.execute(
            text("""
                UPDATE core.aircraft_types
                SET manufacturer = COALESCE(:manufacturer, manufacturer),
                    model = COALESCE(:model, model),
                    description = CASE
                        WHEN :description_set THEN :description
                        ELSE description
                    END
                WHERE aircraft_type_id = :id
                RETURNING *
            """),
            {
                "id": aircraft_type_id,
                "manufacturer": values.get("manufacturer"),
                "model": values.get("model"),
                "description": values.get("description"),
                "description_set": "description" in values
            }
        ).mappings().one()

        db.commit()
        return dict(result)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aircraft type already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def delete_aircraft_type(db, aircraft_type_id: int):
    get_aircraft_type(db, aircraft_type_id)

    try:
        db.execute(
            text("DELETE FROM core.aircraft_types WHERE aircraft_type_id = :id"),
            {"id": aircraft_type_id}
        )
        db.commit()
        return {"message": "Aircraft type deleted"}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aircraft type is used by aircraft or cabins")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")
