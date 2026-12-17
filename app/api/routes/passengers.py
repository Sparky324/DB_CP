from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.passengers import (
    PassengerCreate,
    PassengerUpdate,
    PassengerResponse,
    PassengerListResponse
)
from app.services.passengers import (
    create_passenger,
    list_passengers,
    get_passenger,
    update_passenger,
    delete_passenger
)

router = APIRouter(prefix="/api/passengers", tags=["Passengers"])


@router.post("", response_model=PassengerResponse, status_code=201)
def add_passenger(payload: PassengerCreate, db: Session = Depends(get_db)):
    return create_passenger(db, payload)


@router.get("", response_model=PassengerListResponse)
def list_user_passengers(
    user_id: int = Query(gt=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    sort_by: Literal["passenger_id", "first_name", "last_name", "birth_date"] = "passenger_id",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return list_passengers(
        db,
        user_id,
        search,
        sort_by,
        sort_order,
        limit,
        offset
    )


@router.get("/{passenger_id}", response_model=PassengerResponse)
def get_passenger_info(passenger_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return get_passenger(db, passenger_id)


@router.put("/{passenger_id}", response_model=PassengerResponse)
def update_passenger_info(
    payload: PassengerUpdate,
    passenger_id: int = Path(gt=0),
    db: Session = Depends(get_db)
):
    return update_passenger(db, passenger_id, payload)


@router.delete("/{passenger_id}", status_code=204)
def remove_passenger(passenger_id: int = Path(gt=0), db: Session = Depends(get_db)):
    delete_passenger(db, passenger_id)
