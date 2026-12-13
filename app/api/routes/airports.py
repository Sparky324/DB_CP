from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.airports import AirportListResponse
from app.services.airports import get_airports


router = APIRouter(prefix="/api/airports", tags=["Airports"])


@router.get("", response_model=AirportListResponse)
def list_airports(
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    return get_airports(
        db=db,
        search=search,
        limit=limit,
        offset=offset
    )
