from fastapi import FastAPI, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.api.routes.flights import router as flights_router
from app.api.routes.airports import router as airports_router
from app.api.routes.airlines import router as airlines_router


app = FastAPI(
    title="Airline Booking API",
    description="Система бронирования авиабилетов",
    version="1.0.0"
)


app.include_router(flights_router)
app.include_router(airports_router)
app.include_router(airlines_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def database_health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}