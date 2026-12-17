import argparse
import os

import psycopg
from dotenv import load_dotenv


MATERIALIZED_VIEW = "core.mv_airline_monthly_financials"


def refresh_airline_monthly_financials(
    connection: psycopg.Connection,
    concurrently: bool = False,
) -> None:
    refresh_mode = "CONCURRENTLY " if concurrently else ""
    connection.execute(
        f"REFRESH MATERIALIZED VIEW {refresh_mode}{MATERIALIZED_VIEW}"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Refresh the airline monthly financial materialized view."
    )
    parser.add_argument(
        "--concurrently",
        action="store_true",
        help="refresh without blocking readers (requires the unique MV index)",
    )
    args = parser.parse_args(argv)

    load_dotenv()
    database_url = os.environ.get("OWNER_DATABASE_URL")
    if not database_url:
        raise RuntimeError("OWNER_DATABASE_URL must be configured")

    with psycopg.connect(database_url, autocommit=True) as connection:
        refresh_airline_monthly_financials(
            connection,
            concurrently=args.concurrently,
        )

    print(
        f"Refreshed {MATERIALIZED_VIEW}"
        + (" concurrently" if args.concurrently else "")
    )


if __name__ == "__main__":
    main()
