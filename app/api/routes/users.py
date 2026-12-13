from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.users import UserCreate, UserResponse
from app.services.users import create_user, get_user

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.post("", response_model=UserResponse, status_code=201)
def register_user(payload: UserCreate, db: Session = Depends(get_db)):
    return create_user(db, payload)


@router.get("/{user_id}", response_model=UserResponse)
def get_user_info(user_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return get_user(db, user_id)
