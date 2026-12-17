from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.cabins import (
    CabinCreate,
    CabinUpdate,
    CabinResponse,
    CabinListResponse
)
from app.services.cabins import (
    create_cabin,
    get_cabin,
    list_cabins,
    update_cabin,
    delete_cabin
)

router = APIRouter(prefix="/api/cabins", tags=["Cabins"])


@router.post("", response_model=CabinResponse, status_code=201)
def create(payload: CabinCreate, db: Session = Depends(get_db)):
    return create_cabin(db, payload)


@router.get("", response_model=CabinListResponse)
def list_all(
    aircraft_id: int | None = Query(default=None, gt=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    sort_by: Literal["cabin_id", "cabin_code", "cabin_name", "seat_count"] = "cabin_id",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return list_cabins(
        db,
        aircraft_id=aircraft_id,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset
    )


@router.get("/{cabin_id}", response_model=CabinResponse)
def get_one(cabin_id: int, db: Session = Depends(get_db)):
    return get_cabin(db, cabin_id)


@router.patch("/{cabin_id}", response_model=CabinResponse)
def update(
    cabin_id: int,
    payload: CabinUpdate,
    db: Session = Depends(get_db)
):
    return update_cabin(db, cabin_id, payload)


@router.delete("/{cabin_id}")
def delete(cabin_id: int, db: Session = Depends(get_db)):
    return delete_cabin(db, cabin_id)
