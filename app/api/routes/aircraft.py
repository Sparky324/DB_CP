from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.aircraft import (
    AircraftCreate,
    AircraftUpdate,
    AircraftResponse,
    AircraftListResponse
)
from app.services.aircraft import (
    create_aircraft,
    get_aircraft,
    list_aircraft,
    update_aircraft,
    delete_aircraft
)

router = APIRouter(prefix="/api/aircraft", tags=["Aircraft"])


@router.post("", response_model=AircraftResponse, status_code=201)
def create(payload: AircraftCreate, db: Session = Depends(get_db)):
    return create_aircraft(db, payload)


@router.get("", response_model=AircraftListResponse)
def list_all(
    airline_id: int | None = Query(default=None, gt=0),
    search: str | None = Query(default=None, max_length=100),
    sort_by: Literal["aircraft_id", "registration", "manufacture_year", "status"] = "aircraft_id",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return list_aircraft(
        db,
        limit,
        offset,
        airline_id,
        search,
        sort_by,
        sort_order
    )


@router.get("/{aircraft_id}", response_model=AircraftResponse)
def get_one(aircraft_id: int, db: Session = Depends(get_db)):
    return get_aircraft(db, aircraft_id)


@router.patch("/{aircraft_id}", response_model=AircraftResponse)
def update(
    aircraft_id: int,
    payload: AircraftUpdate,
    db: Session = Depends(get_db)
):
    return update_aircraft(db, aircraft_id, payload)


@router.delete("/{aircraft_id}")
def delete(aircraft_id: int, db: Session = Depends(get_db)):
    return delete_aircraft(db, aircraft_id)
