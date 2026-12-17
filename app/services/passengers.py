from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.passengers import (
    PassengerCreate,
    PassengerUpdate,
    PassengerResponse,
    PassengerListResponse
)

_PASSENGER_COLUMNS = """
    passenger_id, user_id, first_name, last_name, birth_date,
    document_type, document_number, issuing_country
"""

_UPDATE_FIELDS = (
    "first_name",
    "last_name",
    "birth_date",
    "document_type",
    "document_number",
    "issuing_country"
)


def create_passenger(db: Session, payload: PassengerCreate) -> PassengerResponse:
    user = db.execute(
        text("SELECT user_id FROM core.users WHERE user_id = :user_id"),
        {"user_id": payload.user_id}
    ).first()

    if user is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    try:
        row = db.execute(
            text(f"""
                INSERT INTO core.passengers
                    (user_id, first_name, last_name, birth_date,
                     document_type, document_number, issuing_country)
                VALUES
                    (:user_id, :first_name, :last_name, :birth_date,
                     :document_type, :document_number, :issuing_country)
                RETURNING {_PASSENGER_COLUMNS}
            """),
            payload.model_dump()
        ).mappings().one()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Пассажир с таким документом уже существует"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")

    return PassengerResponse(**row)


def list_passengers(
    db: Session,
    user_id: int,
    search: str | None = None,
    sort_by: str = "passenger_id",
    sort_order: str = "asc",
    limit: int = 20,
    offset: int = 0
) -> PassengerListResponse:
    sort_columns = {
        "passenger_id": "passenger_id",
        "first_name": "first_name",
        "last_name": "last_name",
        "birth_date": "birth_date"
    }

    sort_column = sort_columns.get(sort_by)

    if sort_column is None or sort_order not in ("asc", "desc"):
        raise HTTPException(
            status_code=422,
            detail="Invalid sorting parameters"
        )

    sort_direction = sort_order.upper()

    filters = ["user_id = :user_id"]
    params = {
        "user_id": user_id,
        "limit": limit,
        "offset": offset
    }

    if search:
        filters.append("""
            (
                first_name ILIKE :search
                OR last_name ILIKE :search
            )
        """)
        params["search"] = f"%{search}%"

    where_clause = " AND ".join(filters)

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.passengers
            WHERE {where_clause}
        """),
        params
    ).scalar_one()

    rows = db.execute(
        text(f"""
            SELECT {_PASSENGER_COLUMNS}
            FROM core.passengers
            WHERE {where_clause}
            ORDER BY {sort_column} {sort_direction} NULLS LAST, passenger_id ASC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    return PassengerListResponse(
        items=[PassengerResponse(**row) for row in rows],
        total=total,
        limit=limit,
        offset=offset
    )


def get_passenger(db: Session, passenger_id: int) -> PassengerResponse:
    row = db.execute(
        text(f"""
            SELECT {_PASSENGER_COLUMNS}
            FROM core.passengers
            WHERE passenger_id = :passenger_id
        """),
        {"passenger_id": passenger_id}
    ).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail="Пассажир не найден")

    return PassengerResponse(**row)


def update_passenger(
    db: Session,
    passenger_id: int,
    payload: PassengerUpdate
) -> PassengerResponse:
    data = {
        field: value
        for field, value in payload.model_dump(exclude_unset=True).items()
        if value is not None
    }

    if not data:
        raise HTTPException(
            status_code=422,
            detail="Не переданы поля для обновления"
        )

    assignments = ", ".join(
        f"{field} = :{field}"
        for field in _UPDATE_FIELDS
        if field in data
    )
    params = {"passenger_id": passenger_id, **data}

    try:
        row = db.execute(
            text(f"""
                UPDATE core.passengers
                SET {assignments}
                WHERE passenger_id = :passenger_id
                RETURNING {_PASSENGER_COLUMNS}
            """),
            params
        ).mappings().first()

        if row is None:
            db.rollback()
            raise HTTPException(status_code=404, detail="Пассажир не найден")

        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Пассажир с таким документом уже существует"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")

    return PassengerResponse(**row)


def delete_passenger(db: Session, passenger_id: int) -> None:
    try:
        row = db.execute(
            text("""
                DELETE FROM core.passengers
                WHERE passenger_id = :passenger_id
                RETURNING passenger_id
            """),
            {"passenger_id": passenger_id}
        ).first()

        if row is None:
            db.rollback()
            raise HTTPException(status_code=404, detail="Пассажир не найден")

        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Нельзя удалить пассажира, у которого есть билеты"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")
