
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


FlightStatus = Literal[
    "scheduled",
    "boarding",
    "departed",
    "arrived",
    "cancelled",
    "delayed"
]


class FlightCreate(BaseModel):
    airline_id: int = Field(gt=0)
    aircraft_id: int = Field(gt=0)
    flight_number: str = Field(min_length=1, max_length=10)
    departure_airport_id: int = Field(gt=0)
    arrival_airport_id: int = Field(gt=0)
    scheduled_departure: datetime
    scheduled_arrival: datetime
    actual_departure: datetime | None = None
    actual_arrival: datetime | None = None
    status: FlightStatus = "scheduled"


class FlightUpdate(BaseModel):
    airline_id: int | None = Field(default=None, gt=0)
    aircraft_id: int | None = Field(default=None, gt=0)
    flight_number: str | None = Field(default=None, min_length=1, max_length=10)
    departure_airport_id: int | None = Field(default=None, gt=0)
    arrival_airport_id: int | None = Field(default=None, gt=0)
    scheduled_departure: datetime | None = None
    scheduled_arrival: datetime | None = None
    actual_departure: datetime | None = None
    actual_arrival: datetime | None = None
    status: FlightStatus | None = None


class FlightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flight_id: int
    airline_id: int
    aircraft_id: int
    flight_number: str
    departure_airport_id: int
    arrival_airport_id: int
    scheduled_departure: datetime
    scheduled_arrival: datetime
    actual_departure: datetime | None
    actual_arrival: datetime | None
    status: str


class FlightListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    flight_id: int
    flight_number: str
    status: str
    scheduled_departure: datetime
    scheduled_arrival: datetime
    airline_name: str
    departure_airport_code: str
    departure_airport_name: str
    departure_city: str
    arrival_airport_code: str
    arrival_airport_name: str
    arrival_city: str
    min_price: Decimal | None


class FlightListResponse(BaseModel):
    items: list[FlightListItem]
    total: int
    limit: int
    offset: int
