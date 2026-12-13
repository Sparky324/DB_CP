import hashlib
import hmac
import os

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.users import UserCreate, UserResponse

_PBKDF2_ITERATIONS = 100_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = password_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def create_user(db: Session, payload: UserCreate) -> UserResponse:
    try:
        row = db.execute(
            text("""
                INSERT INTO core.users (email, password_hash, full_name, phone)
                VALUES (:email, :password_hash, :full_name, :phone)
                RETURNING user_id, email, full_name, phone, created_at, status
            """),
            {
                "email": payload.email,
                "password_hash": hash_password(payload.password),
                "full_name": payload.full_name,
                "phone": payload.phone
            }
        ).mappings().one()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Пользователь с таким email уже существует"
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера")

    return UserResponse(**row)


def get_user(db: Session, user_id: int) -> UserResponse:
    row = db.execute(
        text("""
            SELECT user_id, email, full_name, phone, created_at, status
            FROM core.users
            WHERE user_id = :user_id
        """),
        {"user_id": user_id}
    ).mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    return UserResponse(**row)
