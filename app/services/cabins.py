from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.cabins import CabinCreate, CabinUpdate


def create_cabin(db: Session, payload: CabinCreate):
    try:
        result = db.execute(
            text("""
                INSERT INTO core.cabins (
                    aircraft_id, cabin_code, cabin_name, seat_count
                )
                VALUES (
                    :aircraft_id, :cabin_code, :cabin_name, :seat_count
                )
                RETURNING *
            """),
            payload.model_dump()
        ).mappings().one()

        db.commit()
        return dict(result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aircraft not found or cabin code already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def get_cabin(db: Session, cabin_id: int):
    result = db.execute(
        text("SELECT * FROM core.cabins WHERE cabin_id = :cabin_id"),
        {"cabin_id": cabin_id}
    ).mappings().first()

    if not result:
        raise HTTPException(status_code=404, detail="Cabin not found")

    return dict(result)


def list_cabins(
    db: Session,
    aircraft_id: int | None = None,
    search: str | None = None,
    sort_by: str = "cabin_id",
    sort_order: str = "asc",
    limit: int = 100,
    offset: int = 0
):
    sort_columns = {
        "cabin_id": "cabin_id",
        "cabin_code": "cabin_code",
        "cabin_name": "cabin_name",
        "seat_count": "seat_count"
    }

    sort_column = sort_columns.get(sort_by)
    if sort_column is None or sort_order not in ("asc", "desc"):
        raise HTTPException(status_code=422, detail="Invalid sorting parameters")

    conditions = []
    params = {"limit": limit, "offset": offset}

    if aircraft_id is not None:
        conditions.append("aircraft_id = :aircraft_id")
        params["aircraft_id"] = aircraft_id

    if search:
        conditions.append(
            "(cabin_code ILIKE :search OR cabin_name ILIKE :search)"
        )
        params["search"] = f"%{search}%"

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    items = db.execute(
        text(f"""
            SELECT *
            FROM core.cabins
            {where}
            ORDER BY {sort_column} {sort_order.upper()} NULLS LAST,
                     cabin_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    total = db.execute(
        text(f"SELECT COUNT(*) FROM core.cabins {where}"),
        params
    ).scalar_one()

    return {
        "items": [dict(item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset
    }


def update_cabin(db: Session, cabin_id: int, payload: CabinUpdate):
    data = payload.model_dump(exclude_unset=True)

    if not data:
        raise HTTPException(status_code=400, detail="No fields to update")

    current = get_cabin(db, cabin_id)
    current.update(data)

    try:
        result = db.execute(
            text("""
                UPDATE core.cabins
                SET aircraft_id = :aircraft_id,
                    cabin_code = :cabin_code,
                    cabin_name = :cabin_name,
                    seat_count = :seat_count
                WHERE cabin_id = :cabin_id
                RETURNING *
            """),
            {
                **current,
                "cabin_id": cabin_id
            }
        ).mappings().one()

        db.commit()
        return dict(result)

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aircraft not found or cabin code already exists")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")


def delete_cabin(db: Session, cabin_id: int):
    try:
        result = db.execute(
            text("""
                DELETE FROM core.cabins
                WHERE cabin_id = :cabin_id
                RETURNING cabin_id
            """),
            {"cabin_id": cabin_id}
        ).scalar_one_or_none()

        if result is None:
            raise HTTPException(status_code=404, detail="Cabin not found")

        db.commit()
        return {"message": "Cabin deleted"}

    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Cabin is referenced by fare classes")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database error")
