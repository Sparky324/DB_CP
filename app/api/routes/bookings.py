from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.bookings import (
    BookingCreate,
    BookingResponse,
    BookingDetailResponse,
    BookingListResponse,
    TicketListResponse,
    PaymentResponse,
    PaymentConfirmationResponse
)
from app.services.bookings import (
    create_booking,
    get_booking,
    list_bookings,
    cancel_booking,
    get_booking_tickets,
    pay_booking,
    confirm_booking,
    pay_and_confirm_booking
)

router = APIRouter(prefix="/api/bookings", tags=["Bookings"])


@router.post("", response_model=BookingResponse, status_code=201)
def add_booking(payload: BookingCreate, db: Session = Depends(get_db)):
    return create_booking(db, payload)


@router.get("", response_model=BookingListResponse)
def list_user_bookings(
    user_id: int = Query(gt=0),
    booking_status: Literal[
        "pending",
        "confirmed",
        "cancelled",
        "expired",
        "refunded",
        "partially_refunded"
    ] | None = None,
    sort_by: Literal["created_at", "total_amount", "status"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return list_bookings(
        db,
        user_id,
        booking_status,
        sort_by,
        sort_order,
        limit,
        offset
    )


@router.get("/{booking_id}", response_model=BookingDetailResponse)
def get_booking_info(booking_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return get_booking(db, booking_id)


@router.post("/{booking_id}/cancel", response_model=BookingResponse)
def cancel_user_booking(booking_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return cancel_booking(db, booking_id)


@router.get("/{booking_id}/tickets", response_model=TicketListResponse)
def list_booking_tickets(booking_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return get_booking_tickets(db, booking_id)


@router.post("/{booking_id}/pay", response_model=PaymentResponse, status_code=201)
def pay_user_booking(booking_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return pay_booking(db, booking_id)


@router.post(
    "/{booking_id}/pay-and-confirm",
    response_model=PaymentConfirmationResponse,
    status_code=201
)
def pay_and_confirm_user_booking(
    booking_id: int = Path(gt=0),
    db: Session = Depends(get_db)
):
    return pay_and_confirm_booking(db, booking_id)


@router.post("/{booking_id}/confirm", response_model=BookingResponse)
def confirm_user_booking(booking_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return confirm_booking(db, booking_id)
