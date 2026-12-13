from sqlalchemy import inspect


def test_all_core_tables_have_primary_keys(test_engine):
    inspector = inspect(test_engine)

    tables = inspector.get_table_names(schema="core")

    assert len(tables) == 13

    for table in tables:
        primary_key = inspector.get_pk_constraint(table, schema="core")
        assert primary_key["constrained_columns"]


def test_foreign_keys_exist(test_engine):
    inspector = inspect(test_engine)

    expected_foreign_keys = {
        "aircraft": {
            "fk_aircraft_airline",
            "fk_aircraft_type"
        },
        "cabins": {
            "fk_cabins_aircraft"
        },
        "flights": {
            "fk_flights_aircraft_airline",
            "fk_flights_departure",
            "fk_flights_arrival"
        },
        "fare_classes": {
            "fk_fare_classes_flight",
            "fk_fare_classes_cabin"
        },
        "passengers": {
            "fk_passengers_user"
        },
        "bookings": {
            "fk_bookings_user"
        },
        "tickets": {
            "fk_tickets_booking",
            "fk_tickets_flight",
            "fk_tickets_passenger",
            "fk_tickets_fare_class"
        },
        "payments": {
            "fk_payments_booking"
        },
        "boarding_passes": {
            "fk_boarding_passes_ticket"
        }
    }

    for table, expected in expected_foreign_keys.items():
        foreign_keys = inspector.get_foreign_keys(table, schema="core")
        actual = {fk["name"] for fk in foreign_keys}

        assert expected.issubset(actual)


def test_unique_constraints_exist(test_engine):
    inspector = inspect(test_engine)

    expected_constraints = {
        "airlines": {"airlines_iata_code_key", "airlines_icao_code_key"},
        "airports": {"airports_iata_code_key"},
        "aircraft": {"aircraft_registration_key"},
        "users": {"users_email_key"},
        "bookings": {"bookings_booking_reference_key"}
    }

    for table, expected in expected_constraints.items():
        constraints = inspector.get_unique_constraints(table, schema="core")
        actual = {constraint["name"] for constraint in constraints}

        assert expected.issubset(actual)


def test_check_constraints_exist(test_engine):
    inspector = inspect(test_engine)

    expected_constraints = {
        "airlines": {"chk_airlines_iata", "chk_airlines_icao"},
        "aircraft": {"chk_aircraft_year", "chk_aircraft_status"},
        "cabins": {"chk_cabins_seat_count"},
        "flights": {
            "chk_flights_airports",
            "chk_flights_schedule",
            "chk_flights_status"
        },
        "fare_classes": {
            "chk_fare_classes_price",
            "chk_fare_classes_quota"
        },
        "tickets": {
            "chk_tickets_price",
            "chk_tickets_status"
        },
        "payments": {
            "chk_payments_amount",
            "chk_payments_status"
        }
    }

    for table, expected in expected_constraints.items():
        constraints = inspector.get_check_constraints(table, schema="core")
        actual = {constraint["name"] for constraint in constraints}

        assert expected.issubset(actual)


def test_ticket_seat_unique_index_exists(test_engine):
    inspector = inspect(test_engine)

    indexes = inspector.get_indexes("tickets", schema="core")

    assert any(
        index["name"] == "uq_tickets_flight_seat"
        and index["unique"]
        for index in indexes
    )


def test_foreign_key_delete_actions(test_engine):
    inspector = inspect(test_engine)

    passengers_fks = inspector.get_foreign_keys(
        "passengers",
        schema="core"
    )

    user_fk = next(
        fk for fk in passengers_fks
        if fk["name"] == "fk_passengers_user"
    )

    assert user_fk["options"]["ondelete"] == "SET NULL"

    import_errors_fks = inspector.get_foreign_keys(
        "import_errors",
        schema="staging"
    )

    batch_fk = next(
        fk for fk in import_errors_fks
        if fk["name"] == "fk_import_errors_batch"
    )

    assert batch_fk["options"]["ondelete"] == "CASCADE"
