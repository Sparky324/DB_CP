from datetime import date, datetime
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel


ItemT = TypeVar("ItemT")


class AnalyticsResponse(BaseModel, Generic[ItemT]):
    total: int
    limit: int
    offset: int
    items: list[ItemT]


class FlightLoadItem(BaseModel):
    flight_id: int
    flight_number: str
    airline_name: str
    departure_airport: str
    arrival_airport: str
    scheduled_departure: datetime
    flight_status: str
    total_seats: int
    occupied_seats: int
    available_seats: int
    load_percentage: Decimal


class RoutePopularityItem(BaseModel):
    departure_airport_id: int
    departure_airport: str
    departure_city: str
    arrival_airport_id: int
    arrival_airport: str
    arrival_city: str
    flight_count: int
    sold_tickets: int


class AirlineRevenueItem(BaseModel):
    airline_id: int
    airline_name: str
    currency: str
    sold_tickets: int
    ticket_revenue: Decimal


class AirlineMonthlyFinancialItem(BaseModel):
    airline_id: int
    airline_name: str
    reporting_month: date
    currency: str
    booking_count: int
    paid_booking_count: int
    gross_payments: Decimal
    refunds: Decimal
    net_revenue: Decimal
    last_transaction_at: datetime


class BookingStatisticsItem(BaseModel):
    booking_date: date
    status: str
    currency: str
    booking_count: int
    total_booking_amount: Decimal
    average_booking_amount: Decimal
