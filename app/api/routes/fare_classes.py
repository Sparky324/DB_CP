
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.fare_classes import (
    FareClassCreate,
    FareClassUpdate,
    FareClassResponse,
    FareClassListResponse
)
from app.services.fare_classes import (
    create_fare_class,
    get_fare_class,
    list_fare_classes,
    update_fare_class,
    delete_fare_class
)


router = APIRouter(prefix="/api/fare-classes", tags=["Fare classes"])


@router.post(
    "",
    response_model=FareClassResponse,
    status_code=status.HTTP_201_CREATED
)
def create_fare_class_endpoint(
    payload: FareClassCreate,
    db: Session = Depends(get_db)
):
    return create_fare_class(db, payload)


@router.get("", response_model=FareClassListResponse)
def list_fare_classes_endpoint(
    flight_id: int | None = Query(default=None, gt=0),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    sort_by: Literal["fare_class_id", "fare_code", "fare_name", "price", "quota"] = "price",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return list_fare_classes(
        db,
        flight_id=flight_id,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset
    )


@router.get("/{fare_class_id}", response_model=FareClassResponse)
def get_fare_class_endpoint(
    fare_class_id: int,
    db: Session = Depends(get_db)
):
    return get_fare_class(db, fare_class_id)


@router.patch("/{fare_class_id}", response_model=FareClassResponse)
def update_fare_class_endpoint(
    fare_class_id: int,
    payload: FareClassUpdate,
    db: Session = Depends(get_db)
):
    return update_fare_class(db, fare_class_id, payload)


@router.delete(
    "/{fare_class_id}",
    status_code=status.HTTP_204_NO_CONTENT
)
def delete_fare_class_endpoint(
    fare_class_id: int,
    db: Session = Depends(get_db)
):
    delete_fare_class(db, fare_class_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
