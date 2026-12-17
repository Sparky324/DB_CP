
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.fare_classes import (
    FareClassCreate,
    FareClassUpdate,
    FareClassResponse,
    FareClassListResponse
)


def create_fare_class(
    db: Session,
    payload: FareClassCreate
) -> FareClassResponse:
    query = text("""
        INSERT INTO core.fare_classes (
            flight_id,
            aircraft_id,
            cabin_id,
            fare_code,
            fare_name,
            price,
            quota
        )
        SELECT
            f.flight_id,
            f.aircraft_id,
            c.cabin_id,
            :fare_code,
            :fare_name,
            :price,
            :quota
        FROM core.flights f
        JOIN core.cabins c
            ON c.cabin_id = :cabin_id
            AND c.aircraft_id = f.aircraft_id
        WHERE f.flight_id = :flight_id
        RETURNING *
    """)

    params = payload.model_dump()

    try:
        result = db.execute(query, params).mappings().first()

        if result is None:
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail="Flight or cabin not found, or cabin belongs to another aircraft"
            )

        db.commit()
        return FareClassResponse(**result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Fare class conflicts with database constraints"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def get_fare_class(
    db: Session,
    fare_class_id: int
) -> FareClassResponse:
    result = db.execute(
        text("""
            SELECT *
            FROM core.fare_classes
            WHERE fare_class_id = :fare_class_id
        """),
        {"fare_class_id": fare_class_id}
    ).mappings().first()

    if result is None:
        raise HTTPException(status_code=404, detail="Fare class not found")

    return FareClassResponse(**result)


def list_fare_classes(
    db: Session,
    flight_id: int | None = None,
    search: str | None = None,
    sort_by: str = "price",
    sort_order: str = "asc",
    limit: int = 20,
    offset: int = 0
) -> FareClassListResponse:
    sort_columns = {
        "fare_class_id": "fare_class_id",
        "fare_code": "fare_code",
        "fare_name": "fare_name",
        "price": "price",
        "quota": "quota"
    }

    sort_column = sort_columns.get(sort_by)
    if sort_column is None or sort_order not in ("asc", "desc"):
        raise HTTPException(status_code=422, detail="Invalid sorting parameters")

    filters = []
    params = {
        "limit": limit,
        "offset": offset
    }

    if flight_id is not None:
        filters.append("flight_id = :flight_id")
        params["flight_id"] = flight_id

    if search:
        filters.append(
            "(fare_code ILIKE :search OR fare_name ILIKE :search)"
        )
        params["search"] = f"%{search}%"

    where_clause = (
        "WHERE " + " AND ".join(filters)
        if filters else ""
    )

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.fare_classes
            {where_clause}
        """),
        params
    ).scalar_one()

    result = db.execute(
        text(f"""
            SELECT *
            FROM core.fare_classes
            {where_clause}
            ORDER BY {sort_column} {sort_order.upper()} NULLS LAST,
                     fare_class_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    return FareClassListResponse(
        items=[FareClassResponse(**row) for row in result],
        total=total,
        limit=limit,
        offset=offset
    )


def update_fare_class(
    db: Session,
    fare_class_id: int,
    payload: FareClassUpdate
) -> FareClassResponse:
    values = payload.model_dump(exclude_unset=True)

    if not values:
        raise HTTPException(status_code=400, detail="No fields to update")

    try:
        current = db.execute(
            text("""
                SELECT flight_id, cabin_id
                FROM core.fare_classes
                WHERE fare_class_id = :fare_class_id
            """),
            {"fare_class_id": fare_class_id}
        ).mappings().first()

        if current is None:
            raise HTTPException(status_code=404, detail="Fare class not found")

        flight_id = values.get("flight_id", current["flight_id"])
        cabin_id = values.get("cabin_id", current["cabin_id"])

        aircraft = db.execute(
            text("""
                SELECT f.aircraft_id
                FROM core.flights f
                JOIN core.cabins c
                    ON c.aircraft_id = f.aircraft_id
                WHERE f.flight_id = :flight_id
                  AND c.cabin_id = :cabin_id
            """),
            {
                "flight_id": flight_id,
                "cabin_id": cabin_id
            }
        ).first()

        if aircraft is None:
            raise HTTPException(
                status_code=422,
                detail="Flight or cabin not found, or cabin belongs to another aircraft"
            )

        values["aircraft_id"] = aircraft[0]
        values["fare_class_id"] = fare_class_id

        assignments = ", ".join(
            f"{field} = :{field}"
            for field in values
        )

        result = db.execute(
            text(f"""
                UPDATE core.fare_classes
                SET {assignments}
                WHERE fare_class_id = :fare_class_id
                RETURNING *
            """),
            values
        ).mappings().one()

        db.commit()
        return FareClassResponse(**result)

    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Fare class conflicts with database constraints"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def delete_fare_class(db: Session, fare_class_id: int) -> None:
    try:
        result = db.execute(
            text("""
                DELETE FROM core.fare_classes
                WHERE fare_class_id = :fare_class_id
                RETURNING fare_class_id
            """),
            {"fare_class_id": fare_class_id}
        ).first()

        if result is None:
            db.rollback()
            raise HTTPException(status_code=404, detail="Fare class not found")

        db.commit()

    except HTTPException:
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Cannot delete fare class because it is referenced by other records"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")
