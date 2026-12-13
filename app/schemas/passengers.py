from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PassengerCreate(BaseModel):
    user_id: int = Field(gt=0)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    birth_date: date
    document_type: str = Field(min_length=1, max_length=30)
    document_number: str = Field(min_length=1, max_length=50)
    issuing_country: str = Field(min_length=1, max_length=100)

    @field_validator("birth_date")
    @classmethod
    def birth_date_in_past(cls, value: date) -> date:
        if value >= date.today():
            raise ValueError("birth_date must be in the past")
        return value


class PassengerUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    birth_date: date | None = None
    document_type: str | None = Field(default=None, min_length=1, max_length=30)
    document_number: str | None = Field(default=None, min_length=1, max_length=50)
    issuing_country: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("birth_date")
    @classmethod
    def birth_date_in_past(cls, value: date | None) -> date | None:
        if value is not None and value >= date.today():
            raise ValueError("birth_date must be in the past")
        return value


class PassengerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    passenger_id: int
    user_id: int | None
    first_name: str
    last_name: str
    birth_date: date
    document_type: str
    document_number: str
    issuing_country: str


class PassengerListResponse(BaseModel):
    items: list[PassengerResponse]
    total: int
    limit: int
    offset: int
