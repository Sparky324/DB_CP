import secrets
import string
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.bookings import (
    BookingCreate,
    BookingResponse,
    BookingDetailResponse,
    BookingListResponse,
    TicketResponse,
    TicketListResponse,
    PaymentResponse,
    PaymentConfirmationResponse
)

_BOOKING_COLUMNS = """
    booking_id, user_id, booking_reference, status,
    created_at, expires_at, total_amount, currency
"""

_TICKET_COLUMNS = """
    ticket_id, booking_id, flight_id, passenger_id, fare_class_id,
    seat_number, price, status, issued_at
"""

_ACTIVE_TICKET_STATUSES = ["booked", "issued", "checked_in"]

_FINAL_BOOKING_STATUSES = {"cancelled", "expired", "refunded", "partially_refunded"}


def _generate_booking_reference() -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(6))


def create_booking(db: Session, payload: BookingCreate) -> BookingResponse:
    user = db.execute(
        text("SELECT user_id FROM core.users WHERE user_id = :user_id"),
        {"user_id": payload.user_id}
    ).first()

    if user is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    passenger_ids = db.execute(
        text("""
            SELECT passenger_id
            FROM core.passengers
            WHERE passenger_id = ANY(:passenger_ids)
              AND user_id = :user_id
        """),
        {"passenger_ids": payload.passenger_ids, "user_id": payload.user_id}
    ).scalars().all()

    if len(passenger_ids) != len(payload.passenger_ids):
        raise HTTPException(
            status_code=404,
            detail="Один или несколько пассажиров не найдены или не принадлежат пользователю"
        )

    fare = db.execute(
        text("""
            SELECT
                fc.price,
                fc.quota,
                f.status AS flight_status,
                f.scheduled_departure
            FROM core.fare_classes fc
            JOIN core.flights f
                ON f.flight_id = fc.flight_id
            WHERE fc.fare_class_id = :fare_class_id
              AND fc.flight_id = :flight_id
        """),
        {"fare_class_id": payload.fare_class_id, "flight_id": payload.flight_id}
    ).mappings().first()

    if fare is None:
        raise HTTPException(
            status_code=404,
            detail="Тариф не найден для указанного рейса"
        )

    if (
        fare["flight_status"] == "cancelled"
        or fare["scheduled_departure"] <= datetime.now(timezone.utc)
    ):
        raise HTTPException(
            status_code=409,
            detail="Рейс недоступен для бронирования"
        )

    occupied = db.execute(
        text("""
            SELECT COUNT(*)
            FROM core.tickets
            WHERE fare_class_id = :fare_class_id
              AND status = ANY(:active_statuses)
        """),
        {
            "fare_class_id": payload.fare_class_id,
            "active_statuses": _ACTIVE_TICKET_STATUSES
        }
    ).scalar_one()

    if occupied + len(payload.passenger_ids) > fare["quota"]:
        raise HTTPException(
            status_code=409,
            detail="Недостаточно мест по выбранному тарифу"
        )

    total_amount = fare["price"] * len(payload.passenger_ids)

    try:
        booking = db.execute(
            text(f"""
                INSERT INTO core.bookings
                    (user_id, booking_reference, status,
                     expires_at, total_amount, currency)
                VALUES
                    (:user_id, :booking_reference, 'pending',
                     CURRENT_TIMESTAMP + INTERVAL '1 hour', :total_amount, 'EUR')
                RETURNING {_BOOKING_COLUMNS}
            """),
            {
                "user_id": payload.user_id,
                "booking_reference": _generate_booking_reference(),
                "total_amount": total_amount
            }
        ).mappings().one()

        for passenger_id in payload.passenger_ids:
            db.execute(
                text("""
                    INSERT INTO core.tickets
                        (booking_id, flight_id, passenger_id,
                         fare_class_id, price, status)
                    VALUES
                        (:booking_id, :flight_id, :passenger_id,
                         :fare_class_id, :price, 'booked')
                """),
                {
                    "booking_id": booking["booking_id"],
                    "flight_id": payload.flight_id,
                    "passenger_id": passenger_id,
                    "fare_class_id": payload.fare_class_id,
                    "price": fare["price"]
                }
            )

        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Не удалось создать бронирование: конфликт данных"
        )
    except SQLAlchemyError as error:
        db.rollback()
        if "no available seats in fare class" in str(error.orig).lower():
            raise HTTPException(
                status_code=409,
                detail="Недостаточно мест по выбранному тарифу"
            ) from error
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")

    return BookingResponse(**booking)


def get_booking(db: Session, booking_id: int) -> BookingDetailResponse:
    row = db.execute(
        text(f"""
            SELECT {_BOOKING_COLUMNS}
            FROM core.bookings
            WHERE booking_id = :booking_id
        """),
        {"booking_id": booking_id}
    ).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail="Бронирование не найдено")

    tickets = db.execute(
        text(f"""
            SELECT {_TICKET_COLUMNS}
            FROM core.tickets
            WHERE booking_id = :booking_id
            ORDER BY ticket_id
        """),
        {"booking_id": booking_id}
    ).mappings().all()

    return BookingDetailResponse(
        **row,
        tickets=[TicketResponse(**ticket) for ticket in tickets]
    )


def list_bookings(
    db: Session,
    user_id: int,
    booking_status: str | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    limit: int = 20,
    offset: int = 0
) -> BookingListResponse:
    sort_columns = {
        "created_at": "created_at",
        "total_amount": "total_amount",
        "status": "status"
    }

    sort_column = sort_columns[sort_by]
    sort_direction = "DESC" if sort_order == "desc" else "ASC"

    filters = ["user_id = :user_id"]
    params = {
        "user_id": user_id,
        "limit": limit,
        "offset": offset
    }

    if booking_status:
        filters.append("status = :booking_status")
        params["booking_status"] = booking_status

    where_clause = " AND ".join(filters)

    total = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM core.bookings
            WHERE {where_clause}
        """),
        params
    ).scalar_one()

    rows = db.execute(
        text(f"""
            SELECT {_BOOKING_COLUMNS}
            FROM core.bookings
            WHERE {where_clause}
            ORDER BY {sort_column} {sort_direction} NULLS LAST, booking_id DESC
            LIMIT :limit OFFSET :offset
        """),
        params
    ).mappings().all()

    return BookingListResponse(
        items=[BookingResponse(**row) for row in rows],
        total=total,
        limit=limit,
        offset=offset
    )



def cancel_booking(db: Session, booking_id: int) -> BookingResponse:
    try:
        row = db.execute(
            text("""
                SELECT *
                FROM core.cancel_booking(:booking_id)
            """),
            {"booking_id": booking_id}
        ).mappings().one()

        db.commit()

    except SQLAlchemyError as error:
        db.rollback()

        message = str(error.orig)

        if "does not exist" in message:
            raise HTTPException(
                status_code=404,
                detail="Бронирование не найдено"
            )

        if "cannot be cancelled" in message:
            raise HTTPException(
                status_code=409,
                detail="Бронирование нельзя отменить в текущем статусе"
            )

        raise HTTPException(
            status_code=500,
            detail="Внутренняя ошибка сервера"
        )

    return BookingResponse(**row)



def get_booking_tickets(db: Session, booking_id: int) -> TicketListResponse:
    booking = db.execute(
        text("""
            SELECT booking_id
            FROM core.bookings
            WHERE booking_id = :booking_id
        """),
        {"booking_id": booking_id}
    ).first()

    if booking is None:
        raise HTTPException(status_code=404, detail="Бронирование не найдено")

    rows = db.execute(
        text(f"""
            SELECT {_TICKET_COLUMNS}
            FROM core.tickets
            WHERE booking_id = :booking_id
            ORDER BY ticket_id
        """),
        {"booking_id": booking_id}
    ).mappings().all()

    return TicketListResponse(
        items=[TicketResponse(**row) for row in rows],
        total=len(rows)
    )


def _create_payment(db: Session, booking_id: int):
    booking = db.execute(
        text("""
            SELECT
                booking_id,
                status,
                total_amount,
                currency,
                (
                    expires_at IS NOT NULL
                    AND expires_at <= CURRENT_TIMESTAMP
                ) AS expired
            FROM core.bookings
            WHERE booking_id = :booking_id
            FOR UPDATE
        """),
        {"booking_id": booking_id}
    ).mappings().first()

    if booking is None:
        raise HTTPException(status_code=404, detail="Бронирование не найдено")

    if booking["status"] != "pending":
        raise HTTPException(
            status_code=409,
            detail="Бронирование не ожидает оплаты"
        )

    if booking["expired"]:
        raise HTTPException(
            status_code=409,
            detail="Срок действия бронирования истёк"
        )

    paid_amount = db.execute(
        text("""
            SELECT COALESCE(
                SUM(
                    CASE
                        WHEN payment_type = 'payment' THEN amount
                        WHEN payment_type = 'refund' THEN -amount
                        ELSE 0
                    END
                ),
                0
            )
            FROM core.payments
            WHERE booking_id = :booking_id
              AND status = 'succeeded'
        """),
        {"booking_id": booking_id}
    ).scalar_one()

    amount = booking["total_amount"] - paid_amount

    if amount <= 0:
        raise HTTPException(
            status_code=409,
            detail="Бронирование уже полностью оплачено"
        )

    return db.execute(
        text("""
            INSERT INTO core.payments (
                booking_id,
                payment_type,
                status,
                amount,
                currency,
                external_reference,
                completed_at
            )
            VALUES (
                :booking_id,
                'payment',
                'succeeded',
                :amount,
                :currency,
                :external_reference,
                CURRENT_TIMESTAMP
            )
            RETURNING
                payment_id,
                booking_id,
                payment_type,
                status,
                amount,
                currency,
                external_reference,
                created_at,
                completed_at
        """),
        {
            "booking_id": booking_id,
            "amount": amount,
            "currency": booking["currency"],
            "external_reference": f"SIM-{secrets.token_urlsafe(18)}"
        }
    ).mappings().one()


def _confirm_booking_row(db: Session, booking_id: int):
    try:
        return db.execute(
            text("""
                SELECT *
                FROM core.confirm_booking(:booking_id)
            """),
            {"booking_id": booking_id}
        ).mappings().one()
    except SQLAlchemyError as error:
        message = str(error.orig).lower()

        if "does not exist" in message:
            raise HTTPException(
                status_code=404,
                detail="Бронирование не найдено"
            ) from error

        if any(value in message for value in (
            "not pending",
            "expired",
            "no active tickets",
            "not fully paid"
        )):
            raise HTTPException(
                status_code=409,
                detail="Невозможно подтвердить бронирование"
            ) from error

        raise


def pay_booking(db: Session, booking_id: int):
    try:
        payment = _create_payment(db, booking_id)
        db.commit()

    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ошибка регистрации платежа")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")

    return PaymentResponse(**payment)


def pay_and_confirm_booking(
    db: Session,
    booking_id: int
) -> PaymentConfirmationResponse:
    try:
        payment = _create_payment(db, booking_id)
        booking = _confirm_booking_row(db, booking_id)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")

    return PaymentConfirmationResponse(
        payment=PaymentResponse(**payment),
        booking=BookingResponse(**booking)
    )


def confirm_booking(db: Session, booking_id: int) -> BookingResponse:
    try:
        row = _confirm_booking_row(db, booking_id)
        db.commit()

    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Внутренняя ошибка сервера"
        )

    return BookingResponse(**row)
