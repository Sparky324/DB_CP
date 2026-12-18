from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BookingCreate(BaseModel):
    user_id: int = Field(gt=0)
    flight_id: int = Field(gt=0)
    fare_class_id: int = Field(gt=0)
    passenger_ids: list[int] = Field(min_length=1, max_length=9)

    @field_validator("passenger_ids")
    @classmethod
    def unique_positive_ids(cls, value: list[int]) -> list[int]:
        if any(passenger_id <= 0 for passenger_id in value):
            raise ValueError("passenger_ids must be positive")
        if len(set(value)) != len(value):
            raise ValueError("passenger_ids must be unique")
        return value


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_id: int
    user_id: int
    booking_reference: str
    status: str
    created_at: datetime
    expires_at: datetime | None
    total_amount: Decimal
    currency: str


class TicketResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticket_id: int
    booking_id: int
    flight_id: int
    passenger_id: int
    fare_class_id: int
    seat_number: str | None
    price: Decimal
    status: str
    issued_at: datetime | None


class BookingDetailResponse(BookingResponse):
    tickets: list[TicketResponse]


class BookingListResponse(BaseModel):
    items: list[BookingResponse]
    total: int
    limit: int
    offset: int


class TicketListResponse(BaseModel):
    items: list[TicketResponse]
    total: int


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payment_id: int
    booking_id: int
    payment_type: str
    status: str
    amount: Decimal
    currency: str
    external_reference: str | None
    created_at: datetime
    completed_at: datetime | None


class PaymentConfirmationResponse(BaseModel):
    payment: PaymentResponse
    booking: BookingResponse
    