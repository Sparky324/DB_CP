import sys
from unittest.mock import MagicMock

import pytest

from scripts import seed_data


@pytest.fixture
def seed_connection(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.return_value.fetchone.return_value = (None,)
    monkeypatch.setenv(
        "OWNER_DATABASE_URL",
        "postgresql://owner:password@localhost/test_database",
    )
    monkeypatch.setattr(
        seed_data.psycopg,
        "connect",
        MagicMock(return_value=connection),
    )
    return connection


def test_seed_mode_does_not_require_generation_tracking(
    monkeypatch,
    seed_connection,
):
    run_seed = MagicMock()
    monkeypatch.setattr(seed_data, "run_seed", run_seed)
    monkeypatch.setattr(sys, "argv", ["seed_data.py", "--mode", "seed"])

    seed_data.main()

    run_seed.assert_called_once_with(seed_connection)
    seed_connection.execute.assert_not_called()


@pytest.mark.parametrize(
    "mode,arguments",
    [
        ("generate", ["--count", "1"]),
        ("cleanup", []),
    ],
)
def test_generated_data_modes_require_generation_tracking(
    monkeypatch,
    seed_connection,
    mode,
    arguments,
):
    monkeypatch.setattr(
        sys,
        "argv",
        ["seed_data.py", "--mode", mode, *arguments],
    )
    monkeypatch.setattr(seed_data, "run_generation", MagicMock())
    monkeypatch.setattr(seed_data, "clean_generated", MagicMock())

    with pytest.raises(RuntimeError, match="Seed tracking tables are missing"):
        seed_data.main()

    seed_connection.execute.assert_called_once_with(
        "SELECT to_regclass('seed.generation_batches')"
    )
