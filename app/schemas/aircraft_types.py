from pydantic import BaseModel, ConfigDict, Field


class AircraftTypeCreate(BaseModel):
    manufacturer: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=100)
    description: str | None = None


class AircraftTypeUpdate(BaseModel):
    manufacturer: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None


class AircraftTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    aircraft_type_id: int
    manufacturer: str
    model: str
    description: str | None


class AircraftTypeListResponse(BaseModel):
    items: list[AircraftTypeResponse]
    total: int
    limit: int
    offset: int
