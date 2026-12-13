from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.airlines import AirlineListResponse
from app.services.airlines import get_airlines


router = APIRouter(prefix="/api/airlines", tags=["Airlines"])


@router.get("", response_model=AirlineListResponse)
def list_airlines(
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return get_airlines(
        db=db,
        search=search,
        limit=limit,
        offset=offset
    )