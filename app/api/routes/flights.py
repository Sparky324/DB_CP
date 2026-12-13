from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.flights import get_flights
from app.schemas.flights import FlightListResponse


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
