from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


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
