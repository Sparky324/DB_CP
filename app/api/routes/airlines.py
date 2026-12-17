
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.airlines import (
    AirlineCreate,
    AirlineUpdate,
    AirlineResponse,
    AirlineListResponse
)
from app.services.airlines import (
    get_airlines,
    create_airline,
    get_airline,
    update_airline,
    delete_airline
)


router = APIRouter(prefix="/api/airlines", tags=["Airlines"])


@router.post("", response_model=AirlineResponse, status_code=201)
def create(payload: AirlineCreate, db: Session = Depends(get_db)):
    return create_airline(db, payload)


@router.get("", response_model=AirlineListResponse)
def list_airlines(
    search: str | None = Query(default=None, max_length=100),
    sort_by: Literal["name", "country", "iata_code", "icao_code"] = "name",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return get_airlines(
        db=db,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset
    )


@router.get("/{airline_id}", response_model=AirlineResponse)
def get_one(airline_id: int, db: Session = Depends(get_db)):
    return get_airline(db, airline_id)


@router.patch("/{airline_id}", response_model=AirlineResponse)
def update(
    airline_id: int,
    payload: AirlineUpdate,
    db: Session = Depends(get_db)
):
    return update_airline(db, airline_id, payload)


@router.delete("/{airline_id}")
def delete(airline_id: int, db: Session = Depends(get_db)):
    return delete_airline(db, airline_id)
