import os

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import Settings, validate_separate_test_database
from app.db import get_db
from app.main import app


settings = Settings()
test_database_url = settings.test_database_url

validate_separate_test_database(settings.database_url, test_database_url)
load_dotenv(".env")

engine = create_engine(test_database_url, pool_pre_ping=True)

TestingSessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    join_transaction_mode="create_savepoint",
)


@pytest.fixture
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    db = TestingSessionLocal(bind=connection)

    try:
        yield db
    finally:
        db.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def test_engine():
    return engine


@pytest.fixture(scope="session")
def owner_engine():
    owner_url = os.environ.get("OWNER_DATABASE_URL")
    if not owner_url:
        pytest.fail("OWNER_DATABASE_URL is required for database-owner checks")

    owner = make_url(owner_url)
    test = make_url(test_database_url)
    if owner.database != test.database:
        pytest.fail("OWNER_DATABASE_URL must target TEST_DATABASE_URL")
    if owner.host != test.host:
        if owner.host == "db" and test.host in ("localhost", "127.0.0.1"):
            owner = owner.set(host=test.host, port=test.port)
        else:
            pytest.fail("OWNER_DATABASE_URL must reach the configured test database")

    return create_engine(owner, pool_pre_ping=True)


@pytest.fixture
def owner_db_session(owner_engine):
    connection = owner_engine.connect()
    transaction = connection.begin()
    db = sessionmaker(
        bind=connection,
        autoflush=False,
        autocommit=False,
        join_transaction_mode="create_savepoint",
    )()

    try:
        yield db
    finally:
        db.close()
        transaction.rollback()
        connection.close()
