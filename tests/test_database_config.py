import pytest

from app.config import validate_separate_test_database


def test_test_database_must_be_configured():
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is not configured"):
        validate_separate_test_database(
            "postgresql://app@localhost/airline_db",
            None,
        )


@pytest.mark.parametrize(
    "application_url,test_url",
    [
        (
            "postgresql://app@localhost/airline_db",
            "postgresql://app@localhost/airline_db",
        ),
        (
            "postgresql://app@localhost/airline_db",
            "postgresql://app@127.0.0.1/airline_db",
        ),
    ],
)
def test_test_database_cannot_match_application_database(
    application_url,
    test_url,
):
    with pytest.raises(
        RuntimeError,
        match="different database from DATABASE_URL",
    ):
        validate_separate_test_database(application_url, test_url)


def test_test_database_can_use_distinct_database_name():
    validate_separate_test_database(
        "postgresql://app@localhost/airline_db",
        "postgresql://app@localhost/airline_test",
    )
