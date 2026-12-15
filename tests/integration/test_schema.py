from sqlalchemy import inspect


def test_required_schemas_exist(test_engine):
    inspector = inspect(test_engine)
    schemas = inspector.get_schema_names()

    assert "core" in schemas
    assert "audit" in schemas
    assert "staging" in schemas


def test_core_tables_exist(test_engine):
    inspector = inspect(test_engine)

    expected_tables = {
        "airlines",
        "airports",
        "aircraft_types",
        "aircraft",
        "cabins",
        "flights",
        "fare_classes",
        "users",
        "passengers",
        "bookings",
        "tickets",
        "payments",
        "boarding_passes"
    }

    actual_tables = set(inspector.get_table_names(schema="core"))

    assert actual_tables == expected_tables


def test_audit_table_exists(test_engine):
    inspector = inspect(test_engine)

    assert "audit_log" in inspector.get_table_names(schema="audit")


def test_staging_tables_exist(test_engine):
    inspector = inspect(test_engine)

    actual_tables = set(inspector.get_table_names(schema="staging"))

    assert actual_tables == {
        "import_batches",
        "import_errors",
        "import_rows"
    }
