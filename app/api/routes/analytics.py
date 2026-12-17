
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.analytics import (
    AirlineMonthlyFinancialItem,
    AirlineRevenueItem,
    AnalyticsResponse,
    BookingStatisticsItem,
    FlightLoadItem,
    RoutePopularityItem,
)
from app.services.analytics import (
    get_airline_monthly_financials,
    get_airline_revenue,
    get_booking_statistics,
    get_flight_load,
    get_route_popularity,
)


router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get(
    "/flight-load",
    response_model=AnalyticsResponse[FlightLoadItem],
)
def flight_load(
    flight_status: str | None = None,
    departure_airport: str | None = Query(default=None, min_length=3, max_length=3),
    arrival_airport: str | None = Query(default=None, min_length=3, max_length=3),
    sort_by: Literal["flight_id", "flight_number", "scheduled_departure", "load_percentage", "available_seats"] = "flight_id",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return get_flight_load(
        db, flight_status, departure_airport, arrival_airport,
        limit, offset, sort_by, sort_order
    )


@router.get(
    "/routes",
    response_model=AnalyticsResponse[RoutePopularityItem],
)
def route_popularity(
    departure_airport_id: int | None = Query(default=None, gt=0),
    arrival_airport_id: int | None = Query(default=None, gt=0),
    sort_by: Literal["flight_count", "sold_tickets", "departure_airport_id", "arrival_airport_id"] = "flight_count",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return get_route_popularity(
        db, departure_airport_id, arrival_airport_id,
        limit, offset, sort_by, sort_order
    )


@router.get(
    "/airline-revenue",
    response_model=AnalyticsResponse[AirlineRevenueItem],
)
def airline_revenue(
    airline_id: int | None = Query(default=None, gt=0),
    sort_by: Literal["airline_id", "currency", "sold_tickets", "ticket_revenue"] = "airline_id",
    sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return get_airline_revenue(
        db, airline_id, limit, offset, sort_by, sort_order
    )


@router.get(
    "/airline-monthly-financials",
    response_model=AnalyticsResponse[AirlineMonthlyFinancialItem],
)
def airline_monthly_financials(
    airline_id: int | None = Query(default=None, gt=0),
    start_month: date | None = None,
    end_month: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    sort_by: Literal[
        "airline_id",
        "airline_name",
        "reporting_month",
        "currency",
        "booking_count",
        "paid_booking_count",
        "gross_payments",
        "refunds",
        "net_revenue",
        "last_transaction_at",
    ] = "reporting_month",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    if start_month is not None and end_month is not None:
        if start_month > end_month:
            raise HTTPException(
                status_code=422,
                detail="start_month must be on or before end_month",
            )

    return get_airline_monthly_financials(
        db,
        airline_id,
        start_month,
        end_month,
        currency,
        limit,
        offset,
        sort_by,
        sort_order,
    )


@router.get(
    "/booking-statistics",
    response_model=AnalyticsResponse[BookingStatisticsItem],
)
def booking_statistics(
    start_date: date | None = None,
    end_date: date | None = None,
    status: str | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    sort_by: Literal["booking_date", "status", "currency", "booking_count", "total_booking_amount", "average_booking_amount"] = "booking_date",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return get_booking_statistics(
        db, start_date, end_date, status, currency,
        limit, offset, sort_by, sort_order
    )
