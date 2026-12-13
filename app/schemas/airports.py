from pydantic import BaseModel, ConfigDict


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
