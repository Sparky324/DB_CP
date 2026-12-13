from pydantic import BaseModel, ConfigDict


class AirlineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    airline_id: int
    iata_code: str
    icao_code: str
    name: str
    country: str


class AirlineListResponse(BaseModel):
    items: list[AirlineResponse]
    total: int