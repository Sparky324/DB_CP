def test_airline_monthly_financials_filters_sorts_and_paginates(client):
    response = client.get(
        "/api/analytics/airline-monthly-financials",
        params={
            "start_month": "2000-01-01",
            "end_month": "2099-12-01",
            "currency": "EUR",
            "sort_by": "net_revenue",
            "sort_order": "desc",
            "limit": 2,
            "offset": 0,
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["limit"] == 2
    assert result["offset"] == 0
    assert result["total"] >= len(result["items"])
    assert len(result["items"]) <= 2
    for item in result["items"]:
        assert item["currency"] == "EUR"
        assert {
            "airline_id",
            "airline_name",
            "reporting_month",
            "booking_count",
            "paid_booking_count",
            "gross_payments",
            "refunds",
            "net_revenue",
            "last_transaction_at",
        }.issubset(item)


def test_airline_monthly_financials_rejects_reversed_period(client):
    response = client.get(
        "/api/analytics/airline-monthly-financials",
        params={
            "start_month": "2026-12-01",
            "end_month": "2026-11-01",
        },
    )

    assert response.status_code == 422
