from fastapi import FastAPI, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.api.routes.flights import router as flights_router
from app.api.routes.airports import router as airports_router
from app.api.routes.airlines import router as airlines_router
from app.api.routes.users import router as users_router
from app.api.routes.passengers import router as passengers_router
from app.api.routes.bookings import router as bookings_router
from app.api.routes.fare_classes import router as fare_classes_router
from app.api.routes.aircraft_types import router as aircraft_types_router
from app.api.routes.aircraft import router as aircraft_router
from app.api.routes.cabins import router as cabins_router
from app.api.routes.analytics import router as analytics_router

app = FastAPI(
    title="Airline Booking API",
    description="Система бронирования авиабилетов",
    version="1.0.0"
)

app.include_router(flights_router)
app.include_router(airports_router)
app.include_router(airlines_router)
app.include_router(users_router)
app.include_router(passengers_router)
app.include_router(bookings_router)
app.include_router(fare_classes_router)
app.include_router(aircraft_types_router)
app.include_router(aircraft_router)
app.include_router(cabins_router)
app.include_router(analytics_router)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/health/db")
def database_health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}
