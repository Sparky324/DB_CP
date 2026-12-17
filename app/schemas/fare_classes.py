
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class FareClassCreate(BaseModel):
    flight_id: int = Field(gt=0)
    cabin_id: int = Field(gt=0)
    fare_code: str = Field(min_length=1, max_length=20)
    fare_name: str = Field(min_length=1, max_length=100)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    quota: int = Field(gt=0)


class FareClassUpdate(BaseModel):
    flight_id: int | None = Field(default=None, gt=0)
    cabin_id: int | None = Field(default=None, gt=0)
    fare_code: str | None = Field(default=None, min_length=1, max_length=20)
    fare_name: str | None = Field(default=None, min_length=1, max_length=100)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    quota: int | None = Field(default=None, gt=0)


class FareClassResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fare_class_id: int
    flight_id: int
    aircraft_id: int
    cabin_id: int
    fare_code: str
    fare_name: str
    price: Decimal
    quota: int


class FareClassListResponse(BaseModel):
    items: list[FareClassResponse]
    total: int
    limit: int
    offset: int
