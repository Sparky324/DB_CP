
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.airports import (
    AirportCreate,
    AirportUpdate,
    AirportResponse,
    AirportListResponse
)
from app.services.airports import (
    get_airports,
    create_airport,
    get_airport,
    update_airport,
    delete_airport
)


router = APIRouter(prefix="/api/airports", tags=["Airports"])


@router.post("", response_model=AirportResponse, status_code=201)
def create(payload: AirportCreate, db: Session = Depends(get_db)):
    return create_airport(db, payload)


@router.get("", response_model=AirportListResponse)
def list_airports(
    search: str | None = Query(default=None, max_length=100),
    sort_by: Literal["name", "city", "country", "iata_code"] = "name",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return get_airports(
        db=db,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset
    )


@router.get("/{airport_id}", response_model=AirportResponse)
def get_one(airport_id: int, db: Session = Depends(get_db)):
    return get_airport(db, airport_id)


@router.patch("/{airport_id}", response_model=AirportResponse)
def update(
    airport_id: int,
    payload: AirportUpdate,
    db: Session = Depends(get_db)
):
    return update_airport(db, airport_id, payload)


@router.delete("/{airport_id}")
def delete(airport_id: int, db: Session = Depends(get_db)):
    return delete_airport(db, airport_id)
