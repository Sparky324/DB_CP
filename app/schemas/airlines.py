from pydantic import BaseModel, ConfigDict, Field 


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


class AirlineCreate(BaseModel):
    iata_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    icao_code: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    name: str = Field(min_length=1, max_length=150)
    country: str = Field(min_length=1, max_length=100)


class AirlineUpdate(BaseModel):
    iata_code: str | None = Field(default=None, min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    icao_code: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    name: str | None = Field(default=None, min_length=1, max_length=150)
    country: str | None = Field(default=None, min_length=1, max_length=100)


class AirlineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    airline_id: int
    iata_code: str
    icao_code: str
    name: str
    country: str
