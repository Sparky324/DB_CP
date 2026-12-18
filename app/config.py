from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    database_url: str
    test_database_url: str | None = None
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()


def validate_separate_test_database(
    database_url: str,
    test_database_url: str | None,
) -> None:
    if not test_database_url:
        raise RuntimeError("TEST_DATABASE_URL is not configured")

    application_database = make_url(database_url).database
    test_database = make_url(test_database_url).database
    if not application_database or not test_database:
        raise RuntimeError(
            "DATABASE_URL and TEST_DATABASE_URL must include a database name"
        )

    if application_database == test_database:
        raise RuntimeError(
            "TEST_DATABASE_URL must target a different database from DATABASE_URL"
        )
