
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.flights import (
    get_flights,
    get_flight,
    create_flight,
    update_flight,
    delete_flight
)
from app.schemas.flights import (
    FlightListResponse,
    FlightResponse,
    FlightCreate,
    FlightUpdate
)


router = APIRouter(prefix="/api/flights", tags=["Flights"])


@router.get("", response_model=FlightListResponse)
def list_flights(
    departure_airport: str | None = Query(default=None, min_length=3, max_length=3),
    arrival_airport: str | None = Query(default=None, min_length=3, max_length=3),
    departure_date: date | None = None,
    status: Literal[
        "scheduled",
        "boarding",
        "departed",
        "arrived",
        "cancelled",
        "delayed"
    ] | None = None,
    sort_by: Literal["departure", "arrival", "price"] = "departure",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return get_flights(
        db=db,
        departure_airport=departure_airport,
        arrival_airport=arrival_airport,
        departure_date=departure_date,
        status=status,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset
    )


@router.post("", response_model=FlightResponse, status_code=status.HTTP_201_CREATED)
def create_flight_endpoint(
    payload: FlightCreate,
    db: Session = Depends(get_db)
):
    return create_flight(db, payload)


@router.get("/{flight_id}", response_model=FlightResponse)
def get_flight_endpoint(
    flight_id: int,
    db: Session = Depends(get_db)
):
    return get_flight(db, flight_id)


@router.patch("/{flight_id}", response_model=FlightResponse)
def update_flight_endpoint(
    flight_id: int,
    payload: FlightUpdate,
    db: Session = Depends(get_db)
):
    return update_flight(db, flight_id, payload)


@router.delete("/{flight_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_flight_endpoint(
    flight_id: int,
    db: Session = Depends(get_db)
):
    delete_flight(db, flight_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
