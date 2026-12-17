from pydantic import BaseModel, ConfigDict, Field


class AirportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    airport_id: int
    iata_code: str
    icao_code: str | None
    name: str
    city: str
    country: str
    timezone: str


class AirportListResponse(BaseModel):
    items: list[AirportResponse]
    total: int


class AirportCreate(BaseModel):
    iata_code: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    icao_code: str | None = Field(default=None, min_length=4, max_length=4, pattern=r"^[A-Z]{4}$")
    name: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    country: str = Field(min_length=1, max_length=100)
    timezone: str = Field(min_length=1, max_length=100)


class AirportUpdate(BaseModel):
    iata_code: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    icao_code: str | None = Field(default=None, min_length=4, max_length=4, pattern=r"^[A-Z]{4}$")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    country: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)

