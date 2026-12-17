from pydantic import BaseModel, ConfigDict, Field


class CabinCreate(BaseModel):
    aircraft_id: int = Field(gt=0)
    cabin_code: str = Field(min_length=1, max_length=20)
    cabin_name: str = Field(min_length=1, max_length=50)
    seat_count: int = Field(gt=0)


class CabinUpdate(BaseModel):
    aircraft_id: int | None = Field(default=None, gt=0)
    cabin_code: str | None = Field(default=None, min_length=1, max_length=20)
    cabin_name: str | None = Field(default=None, min_length=1, max_length=50)
    seat_count: int | None = Field(default=None, gt=0)


class CabinResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cabin_id: int
    aircraft_id: int
    cabin_code: str
    cabin_name: str
    seat_count: int


class CabinListResponse(BaseModel):
    items: list[CabinResponse]
    total: int
    limit: int
    offset: int
