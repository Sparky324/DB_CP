
from datetime import date
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.analytics import (
    AirlineMonthlyFinancialItem,
    AirlineRevenueItem,
    AnalyticsResponse,
    BookingStatisticsItem,
    FlightLoadItem,
    RoutePopularityItem,
)


ItemT = TypeVar("ItemT", bound=BaseModel)


def _get_page(
    db: Session,
    query: str,
    count_query: str,
    params: dict,
    model: type[ItemT],
    limit: int,
    offset: int,
    sort_by: str,
    sort_order: str,
    allowed_sort_fields: dict[str, str],
) -> AnalyticsResponse[ItemT]:
    if sort_by not in allowed_sort_fields:
        raise ValueError("Unsupported sort field")

    if sort_order not in ("asc", "desc"):
        raise ValueError("Unsupported sort order")

    order_column = allowed_sort_fields[sort_by]
    order_direction = sort_order.upper()

    total = db.execute(text(count_query), params).scalar_one()
    rows = db.execute(
        text(
            query.format(
                order_column=order_column,
                order_direction=order_direction,
            )
        ),
        {**params, "limit": limit, "offset": offset},
    ).mappings().all()

    return AnalyticsResponse[model](
        total=total,
        limit=limit,
        offset=offset,
        items=[model(**row) for row in rows],
    )


def get_flight_load(
    db: Session,
    flight_status: str | None,
    departure_airport: str | None,
    arrival_airport: str | None,
    limit: int,
    offset: int,
    sort_by: str = "flight_id",
    sort_order: str = "asc",
) -> AnalyticsResponse[FlightLoadItem]:
    filters = []
    params = {}

    if flight_status is not None:
        filters.append("flight_status = :flight_status")
        params["flight_status"] = flight_status
    if departure_airport is not None:
        filters.append("departure_airport = :departure_airport")
        params["departure_airport"] = departure_airport.upper()
    if arrival_airport is not None:
        filters.append("arrival_airport = :arrival_airport")
        params["arrival_airport"] = arrival_airport.upper()

    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""

    return _get_page(
        db,
        f"""
            SELECT *
            FROM core.v_flight_load
            {where_clause}
            ORDER BY {{order_column}} {{order_direction}}, flight_id
            LIMIT :limit OFFSET :offset
        """,
        f"SELECT COUNT(*) FROM core.v_flight_load{where_clause}",
        params,
        FlightLoadItem,
        limit,
        offset,
        sort_by,
        sort_order,
        {
            "flight_id": "flight_id",
            "flight_number": "flight_number",
            "scheduled_departure": "scheduled_departure",
            "load_percentage": "load_percentage",
            "available_seats": "available_seats",
        },
    )


def get_route_popularity(
    db: Session,
    departure_airport_id: int | None,
    arrival_airport_id: int | None,
    limit: int,
    offset: int,
    sort_by: str = "flight_count",
    sort_order: str = "desc",
) -> AnalyticsResponse[RoutePopularityItem]:
    filters = []
    params = {}

    if departure_airport_id is not None:
        filters.append("departure_airport_id = :departure_airport_id")
        params["departure_airport_id"] = departure_airport_id
    if arrival_airport_id is not None:
        filters.append("arrival_airport_id = :arrival_airport_id")
        params["arrival_airport_id"] = arrival_airport_id

    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""

    return _get_page(
        db,
        f"""
            SELECT *
            FROM core.v_route_popularity
            {where_clause}
            ORDER BY {{order_column}} {{order_direction}},
                     departure_airport_id, arrival_airport_id
            LIMIT :limit OFFSET :offset
        """,
        f"SELECT COUNT(*) FROM core.v_route_popularity{where_clause}",
        params,
        RoutePopularityItem,
        limit,
        offset,
        sort_by,
        sort_order,
        {
            "flight_count": "flight_count",
            "sold_tickets": "sold_tickets",
            "departure_airport_id": "departure_airport_id",
            "arrival_airport_id": "arrival_airport_id",
        },
    )


def get_airline_revenue(
    db: Session,
    airline_id: int | None,
    limit: int,
    offset: int,
    sort_by: str = "airline_id",
    sort_order: str = "asc",
) -> AnalyticsResponse[AirlineRevenueItem]:
    filters = []
    params = {}

    if airline_id is not None:
        filters.append("airline_id = :airline_id")
        params["airline_id"] = airline_id

    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""

    return _get_page(
        db,
        f"""
            SELECT *
            FROM core.v_airline_revenue
            {where_clause}
            ORDER BY {{order_column}} {{order_direction}}, airline_id, currency
            LIMIT :limit OFFSET :offset
        """,
        f"SELECT COUNT(*) FROM core.v_airline_revenue{where_clause}",
        params,
        AirlineRevenueItem,
        limit,
        offset,
        sort_by,
        sort_order,
        {
            "airline_id": "airline_id",
            "currency": "currency",
            "sold_tickets": "sold_tickets",
            "ticket_revenue": "ticket_revenue",
        },
    )


def get_airline_monthly_financials(
    db: Session,
    airline_id: int | None,
    start_month: date | None,
    end_month: date | None,
    currency: str | None,
    limit: int,
    offset: int,
    sort_by: str = "reporting_month",
    sort_order: str = "desc",
) -> AnalyticsResponse[AirlineMonthlyFinancialItem]:
    filters = []
    params = {}

    if airline_id is not None:
        filters.append("airline_id = :airline_id")
        params["airline_id"] = airline_id
    if start_month is not None:
        filters.append("reporting_month >= :start_month")
        params["start_month"] = start_month
    if end_month is not None:
        filters.append("reporting_month <= :end_month")
        params["end_month"] = end_month
    if currency is not None:
        filters.append("currency = :currency")
        params["currency"] = currency.upper()

    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""

    return _get_page(
        db,
        f"""
            SELECT *
            FROM core.mv_airline_monthly_financials
            {where_clause}
            ORDER BY {{order_column}} {{order_direction}},
                     airline_id, currency, reporting_month
            LIMIT :limit OFFSET :offset
        """,
        "SELECT COUNT(*) FROM core.mv_airline_monthly_financials"
        + where_clause,
        params,
        AirlineMonthlyFinancialItem,
        limit,
        offset,
        sort_by,
        sort_order,
        {
            "airline_id": "airline_id",
            "airline_name": "airline_name",
            "reporting_month": "reporting_month",
            "currency": "currency",
            "booking_count": "booking_count",
            "paid_booking_count": "paid_booking_count",
            "gross_payments": "gross_payments",
            "refunds": "refunds",
            "net_revenue": "net_revenue",
            "last_transaction_at": "last_transaction_at",
        },
    )


def get_booking_statistics(
    db: Session,
    start_date: date | None,
    end_date: date | None,
    status: str | None,
    currency: str | None,
    limit: int,
    offset: int,
    sort_by: str = "booking_date",
    sort_order: str = "desc",
) -> AnalyticsResponse[BookingStatisticsItem]:
    filters = []
    params = {}

    if start_date is not None:
        filters.append("booking_date >= :start_date")
        params["start_date"] = start_date
    if end_date is not None:
        filters.append("booking_date <= :end_date")
        params["end_date"] = end_date
    if status is not None:
        filters.append("status = :status")
        params["status"] = status
    if currency is not None:
        filters.append("currency = :currency")
        params["currency"] = currency.upper()

    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""

    return _get_page(
        db,
        f"""
            SELECT *
            FROM core.v_booking_statistics
            {where_clause}
            ORDER BY {{order_column}} {{order_direction}},
                     booking_date DESC, status, currency
            LIMIT :limit OFFSET :offset
        """,
        f"SELECT COUNT(*) FROM core.v_booking_statistics{where_clause}",
        params,
        BookingStatisticsItem,
        limit,
        offset,
        sort_by,
        sort_order,
        {
            "booking_date": "booking_date",
            "status": "status",
            "currency": "currency",
            "booking_count": "booking_count",
            "total_booking_amount": "total_booking_amount",
            "average_booking_amount": "average_booking_amount",
        },
    )
