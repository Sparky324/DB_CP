from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.aircraft_types import (
    AircraftTypeCreate,
    AircraftTypeUpdate,
    AircraftTypeResponse,
    AircraftTypeListResponse
)
from app.services.aircraft_types import (
    create_aircraft_type,
    get_aircraft_type,
    list_aircraft_types,
    update_aircraft_type,
    delete_aircraft_type
)

router = APIRouter(prefix="/api/aircraft-types", tags=["Aircraft types"])


@router.post("", response_model=AircraftTypeResponse, status_code=201)
def create(payload: AircraftTypeCreate, db: Session = Depends(get_db)):
    return create_aircraft_type(db, payload)


@router.get("", response_model=AircraftTypeListResponse)
def list_all(
    search: str | None = Query(default=None, max_length=100),
    sort_by: Literal["aircraft_type_id", "manufacturer", "model"] = "aircraft_type_id",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    return list_aircraft_types(
        db,
        limit,
        offset,
        search,
        sort_by,
        sort_order
    )


@router.get("/{aircraft_type_id}", response_model=AircraftTypeResponse)
def get_one(aircraft_type_id: int, db: Session = Depends(get_db)):
    return get_aircraft_type(db, aircraft_type_id)


@router.patch("/{aircraft_type_id}", response_model=AircraftTypeResponse)
def update(
    aircraft_type_id: int,
    payload: AircraftTypeUpdate,
    db: Session = Depends(get_db)
):
    return update_aircraft_type(db, aircraft_type_id, payload)


@router.delete("/{aircraft_type_id}")
def delete(aircraft_type_id: int, db: Session = Depends(get_db)):
    return delete_aircraft_type(db, aircraft_type_id)
