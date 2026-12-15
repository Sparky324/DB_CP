import hashlib
import os
import re
from pathlib import Path
from dotenv import load_dotenv

import psycopg

load_dotenv()
MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "db" / "migrations"
MIGRATION_PATTERN = re.compile(r"^V(\d+)__.+\.sql$")
LOCK_KEY = 2026121401

EXPECTED_V001_TABLES = [
    "core.airlines",
    "core.airports",
    "core.aircraft_types",
    "core.aircraft",
    "core.cabins",
    "core.flights",
    "core.fare_classes",
    "core.users",
    "core.passengers",
    "core.bookings",
    "core.tickets",
    "core.payments",
    "core.boarding_passes",
    "audit.audit_log",
    "staging.import_batches",
    "staging.import_errors",
]


def get_migrations():
    migrations = []

    for path in MIGRATIONS_DIR.glob("*.sql"):
        match = MIGRATION_PATTERN.match(path.name)

        if match:
            migrations.append((int(match.group(1)), path))

    migrations.sort(key=lambda item: item[0])

    versions = [version for version, _ in migrations]

    if len(versions) != len(set(versions)):
        raise RuntimeError("Duplicate migration versions found")

    return migrations


def get_checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def remove_transaction_wrapper(sql):
    lines = sql.strip().splitlines()

    if (
        lines
        and lines[0].strip().upper() == "BEGIN;"
        and lines[-1].strip().upper() == "COMMIT;"
    ):
        lines = lines[1:-1]

    return "\n".join(lines)


def create_migration_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS public.schema_migrations (
            version INTEGER PRIMARY KEY,
            filename TEXT NOT NULL UNIQUE,
            checksum TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def baseline_existing_database(conn, migrations):
    applied = conn.execute(
        "SELECT COUNT(*) FROM public.schema_migrations"
    ).fetchone()[0]

    if applied:
        return

    existing_tables = sum(
        conn.execute(
            "SELECT to_regclass(%s)",
            (table_name,)
        ).fetchone()[0] is not None
        for table_name in EXPECTED_V001_TABLES
    )

    existing_schemas = sum(
        conn.execute(
            "SELECT to_regnamespace(%s)",
            (schema_name,)
        ).fetchone()[0] is not None
        for schema_name in ("core", "audit", "staging")
    )

    if existing_tables == 0 and existing_schemas == 0:
        return

    if existing_tables != len(EXPECTED_V001_TABLES):
        raise RuntimeError(
            "Database contains an incomplete V001 structure. "
            "Automatic baseline is aborted."
        )

    v001 = next(
        (
            path
            for version, path in migrations
            if version == 1
        ),
        None
    )

    if v001 is None:
        raise RuntimeError("V001 migration file was not found")

    conn.execute(
        """
        INSERT INTO public.schema_migrations
            (version, filename, checksum)
        VALUES (%s, %s, %s)
        """,
        (1, v001.name, get_checksum(v001))
    )

    print("Existing V001 structure registered in migration history")


def apply_migrations(conn, migrations):
    applied = {
        row[0]: (row[1], row[2])
        for row in conn.execute(
            "SELECT version, filename, checksum "
            "FROM public.schema_migrations"
        ).fetchall()
    }

    for version, path in migrations:
        checksum = get_checksum(path)

        if version in applied:
            filename, previous_checksum = applied[version]

            if filename != path.name or previous_checksum != checksum:
                raise RuntimeError(
                    f"Applied migration V{version:03d} was modified"
                )

            print(f"V{version:03d} already applied")
            continue

        sql = remove_transaction_wrapper(path.read_text(encoding="utf-8"))

        with conn.transaction():
            conn.execute(sql, prepare=False)
            conn.execute(
                """
                INSERT INTO public.schema_migrations
                    (version, filename, checksum)
                VALUES (%s, %s, %s)
                """,
                (version, path.name, checksum)
            )

        print(f"Applied {path.name}")


def main():
    database_url = os.environ["OWNER_DATABASE_URL"]
    migrations = get_migrations()

    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))

        create_migration_table(conn)
        baseline_existing_database(conn, migrations)
        apply_migrations(conn, migrations)

    print("Database migrations completed")


if __name__ == "__main__":
    main()
