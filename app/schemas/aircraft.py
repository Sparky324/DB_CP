from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AircraftCreate(BaseModel):
    airline_id: int = Field(gt=0)
    aircraft_type_id: int = Field(gt=0)
    registration: str = Field(min_length=1, max_length=20)
    manufacture_year: int | None = Field(default=None, ge=1950, le=2100)
    status: Literal["active", "maintenance", "retired"] = "active"


class AircraftUpdate(BaseModel):
    airline_id: int | None = Field(default=None, gt=0)
    aircraft_type_id: int | None = Field(default=None, gt=0)
    registration: str | None = Field(default=None, min_length=1, max_length=20)
    manufacture_year: int | None = Field(default=None, ge=1950, le=2100)
    status: Literal["active", "maintenance", "retired"] | None = None


class AircraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    aircraft_id: int
    airline_id: int
    aircraft_type_id: int
    registration: str
    manufacture_year: int | None
    status: str


class AircraftListResponse(BaseModel):
    items: list[AircraftResponse]
    total: int
    limit: int
    offset: int
