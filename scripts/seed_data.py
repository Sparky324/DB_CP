import argparse
import hashlib
import os
import random
import string
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from math import ceil

import psycopg
from dotenv import load_dotenv


AIRLINES = (
    ("LH", "DLH", "Lufthansa", "Germany"),
    ("AF", "AFR", "Air France", "France"),
    ("BA", "BAW", "British Airways", "United Kingdom"),
    ("KL", "KLM", "KLM Royal Dutch Airlines", "Netherlands"),
    ("IB", "IBE", "Iberia", "Spain"),
    ("AZ", "ITY", "ITA Airways", "Italy"),
    ("SK", "SAS", "Scandinavian Airlines", "Sweden"),
    ("AY", "FIN", "Finnair", "Finland"),
)

AIRPORTS = (
    ("FRA", "EDDF", "Frankfurt Airport", "Frankfurt", "Germany", "Europe/Berlin"),
    ("MUC", "EDDM", "Munich Airport", "Munich", "Germany", "Europe/Berlin"),
    ("BER", "EDDB", "Berlin Brandenburg Airport", "Berlin", "Germany", "Europe/Berlin"),
    ("CDG", "LFPG", "Charles de Gaulle Airport", "Paris", "France", "Europe/Paris"),
    ("ORY", "LFPO", "Orly Airport", "Paris", "France", "Europe/Paris"),
    ("LHR", "EGLL", "Heathrow Airport", "London", "United Kingdom", "Europe/London"),
    ("LGW", "EGKK", "Gatwick Airport", "London", "United Kingdom", "Europe/London"),
    ("AMS", "EHAM", "Amsterdam Airport Schiphol", "Amsterdam", "Netherlands", "Europe/Amsterdam"),
    ("MAD", "LEMD", "Adolfo Suárez Madrid–Barajas Airport", "Madrid", "Spain", "Europe/Madrid"),
    ("BCN", "LEBL", "Barcelona–El Prat Airport", "Barcelona", "Spain", "Europe/Madrid"),
    ("FCO", "LIRF", "Leonardo da Vinci–Fiumicino Airport", "Rome", "Italy", "Europe/Rome"),
    ("MXP", "LIMC", "Milan Malpensa Airport", "Milan", "Italy", "Europe/Rome"),
    ("CPH", "EKCH", "Copenhagen Airport", "Copenhagen", "Denmark", "Europe/Copenhagen"),
    ("ARN", "ESSA", "Stockholm Arlanda Airport", "Stockholm", "Sweden", "Europe/Stockholm"),
    ("HEL", "EFHK", "Helsinki Airport", "Helsinki", "Finland", "Europe/Helsinki"),
    ("ZRH", "LSZH", "Zurich Airport", "Zurich", "Switzerland", "Europe/Zurich"),
)

AIRCRAFT_TYPES = (
    ("Airbus", "A320", "Single-aisle narrow-body passenger aircraft"),
    ("Airbus", "A321neo", "Single-aisle narrow-body passenger aircraft"),
    ("Boeing", "737-800", "Single-aisle narrow-body passenger aircraft"),
    ("Boeing", "787-9", "Wide-body long-haul passenger aircraft"),
    ("Embraer", "E195-E2", "Regional narrow-body passenger aircraft"),
    ("Airbus", "A350-900", "Wide-body long-haul passenger aircraft"),
)

FIRST_NAMES = (
    "Anna", "Sofia", "Marta", "Elena", "Laura", "Isabella", "Emma", "Nina",
    "Lukas", "Noah", "Leon", "Marco", "Daniel", "Oliver", "David", "Felix",
)
LAST_NAMES = (
    "Muller", "Schmidt", "Martin", "Bernard", "Dubois", "Smith", "Taylor",
    "Jansen", "Garcia", "Rossi", "Andersen", "Johansson", "Virtanen", "Meier",
)
DOCUMENT_COUNTRIES = tuple(airport[4] for airport in AIRPORTS)
TRACKED_TABLES = (
    "users",
    "passengers",
    "bookings",
    "tickets",
    "payments",
    "flights",
    "fare_classes",
)
SEED_FLIGHT_COUNT = 240
SEED_USER_COUNT = 240
SEED_PASSENGER_COUNT = 360
GENERATION_BATCH_SIZE = 250
USER_INSERT_BATCH_SIZE = 1000
GENERATION_MAX_COUNT = 99_999_999
PASSWORD_HASH = "pbkdf2_sha256$100000$" + hashlib.sha256(
    b"airline-booking-demo-seed"
).digest()[:16].hex() + "$" + hashlib.pbkdf2_hmac(
    "sha256",
    b"seed-only-password",
    hashlib.sha256(b"airline-booking-demo-seed").digest()[:16],
    100_000,
).hex()
DEMO_EMAIL_DOMAIN = "example.com"


def _read_ids(conn, query, values):
    rows = conn.execute(query, (values,)).fetchall()
    return {row[0].strip() if isinstance(row[0], str) else row[0]: row[1] for row in rows}


def _require_all(mapping, keys, description):
    missing = [key for key in keys if key not in mapping]
    if missing:
        raise RuntimeError(f"Could not resolve {description}: {missing[:5]}")


def ensure_catalog(conn):
    conn.cursor().executemany(
        """
        INSERT INTO core.airlines (iata_code, icao_code, name, country)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        """,
        AIRLINES,
    )
    conn.cursor().executemany(
        """
        INSERT INTO core.airports
            (iata_code, icao_code, name, city, country, timezone)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        """,
        AIRPORTS,
    )
    conn.cursor().executemany(
        """
        INSERT INTO core.aircraft_types (manufacturer, model, description)
        VALUES (%s, %s, %s)
        ON CONFLICT (manufacturer, model) DO NOTHING
        """,
        AIRCRAFT_TYPES,
    )

    airline_ids = _read_ids(
        conn,
        "SELECT iata_code, airline_id FROM core.airlines "
        "WHERE iata_code = ANY(%s)",
        [row[0] for row in AIRLINES],
    )
    airport_ids = _read_ids(
        conn,
        "SELECT iata_code, airport_id FROM core.airports "
        "WHERE iata_code = ANY(%s)",
        [row[0] for row in AIRPORTS],
    )
    type_keys = [(manufacturer, model) for manufacturer, model, _ in AIRCRAFT_TYPES]
    type_rows = conn.execute(
        """
        SELECT aircraft_type_id, manufacturer, model
        FROM core.aircraft_types
        WHERE manufacturer = ANY(%s)
        """,
        ([manufacturer for manufacturer, _ in type_keys],),
    ).fetchall()
    type_ids = {
        (row[1], row[2]): row[0]
        for row in type_rows
        if (row[1], row[2]) in type_keys
    }
    _require_all(airline_ids, [row[0] for row in AIRLINES], "seed airlines")
    _require_all(airport_ids, [row[0] for row in AIRPORTS], "seed airports")
    _require_all(type_ids, type_keys, "seed aircraft types")

    aircraft_rows = []
    for airline_index, airline in enumerate(AIRLINES):
        for aircraft_index in range(3):
            aircraft_rows.append(
                (
                    airline_ids[airline[0]],
                    type_ids[AIRCRAFT_TYPES[(airline_index + aircraft_index) % len(AIRCRAFT_TYPES)][:2]],
                    f"DBSEED{airline_index:02d}{aircraft_index:02d}",
                    2015 + ((airline_index * 3 + aircraft_index) % 10),
                )
            )
    conn.cursor().executemany(
        """
        INSERT INTO core.aircraft
            (airline_id, aircraft_type_id, registration, manufacture_year)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (registration) DO NOTHING
        """,
        aircraft_rows,
    )

    registrations = [row[2] for row in aircraft_rows]
    aircraft_ids = _read_ids(
        conn,
        "SELECT registration, aircraft_id FROM core.aircraft "
        "WHERE registration = ANY(%s)",
        registrations,
    )
    _require_all(aircraft_ids, registrations, "seed aircraft")
    stored_aircraft = conn.execute(
        """
        SELECT aircraft_id, airline_id, aircraft_type_id, registration
        FROM core.aircraft
        WHERE registration = ANY(%s)
        """,
        (registrations,),
    ).fetchall()
    expected_aircraft = {
        row[2]: (row[0], row[1])
        for row in aircraft_rows
    }
    for aircraft_id, airline_id, aircraft_type_id, registration in stored_aircraft:
        if (airline_id, aircraft_type_id) != expected_aircraft[registration]:
            raise RuntimeError(f"Existing aircraft {registration} conflicts with seed data")
    cabin_rows = []
    for aircraft_row in aircraft_rows:
        aircraft_id = aircraft_ids[aircraft_row[2]]
        cabin_rows.extend(
            (
                (aircraft_id, "Y", "Economy", 180),
                (aircraft_id, "J", "Business", 36),
            )
        )
    conn.cursor().executemany(
        """
        INSERT INTO core.cabins (aircraft_id, cabin_code, cabin_name, seat_count)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (aircraft_id, cabin_code) DO NOTHING
        """,
        cabin_rows,
    )
    cabin_rows_by_aircraft = conn.execute(
        """
        SELECT cabin_id, aircraft_id, cabin_code
        FROM core.cabins
        WHERE aircraft_id = ANY(%s)
          AND cabin_code IN ('Y', 'J')
        """,
        ([aircraft_ids[registration] for registration in registrations],),
    ).fetchall()
    cabin_ids = {
        (row[1], row[2]): row[0]
        for row in cabin_rows_by_aircraft
    }

    aircraft_by_airline = {}
    for row in aircraft_rows:
        airline_id = row[0]
        aircraft_by_airline.setdefault(airline_id, []).append(aircraft_ids[row[2]])

    return {
        "airlines": airline_ids,
        "airports": airport_ids,
        "aircraft": aircraft_ids,
        "aircraft_by_airline": aircraft_by_airline,
        "cabins": cabin_ids,
        "seed_registrations": registrations,
    }


def _seed_flights_and_fares(conn, catalog):
    now = datetime.now(timezone.utc)
    desired = []
    for index in range(SEED_FLIGHT_COUNT):
        airline = AIRLINES[index % len(AIRLINES)]
        airline_id = catalog["airlines"][airline[0]]
        aircraft_id = catalog["aircraft_by_airline"][airline_id][(index // len(AIRLINES)) % 3]
        departure = AIRPORTS[index % len(AIRPORTS)]
        arrival_index = (index % len(AIRPORTS) + (index % (len(AIRPORTS) - 1)) + 1) % len(AIRPORTS)
        arrival = AIRPORTS[arrival_index]
        scheduled_departure = now.replace(
            hour=(6 + index % 14),
            minute=0,
            second=0,
            microsecond=0,
        ) + timedelta(days=7 + (index * 7) % 180)
        desired.append(
            (
                index,
                airline_id,
                aircraft_id,
                f"SD{index:04d}",
                catalog["airports"][departure[0]],
                catalog["airports"][arrival[0]],
                scheduled_departure,
                scheduled_departure + timedelta(hours=1 + index % 5, minutes=30),
            )
        )

    flight_numbers = [row[3] for row in desired]
    flight_keys = [(row[1], row[3]) for row in desired]
    existing_keys = {
        (row[0], row[1])
        for row in conn.execute(
            """
            SELECT airline_id, flight_number
            FROM core.flights
            WHERE flight_number = ANY(%s)
            """,
            (flight_numbers,),
        ).fetchall()
    }
    new_flights = [row for row in desired if (row[1], row[3]) not in existing_keys]
    conn.cursor().executemany(
        """
        INSERT INTO core.flights (
            airline_id, aircraft_id, flight_number, departure_airport_id,
            arrival_airport_id, scheduled_departure, scheduled_arrival, status
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'scheduled')
        """,
        [row[1:] for row in new_flights],
    )

    flight_rows = conn.execute(
        """
        SELECT flight_id, airline_id, aircraft_id, flight_number,
               departure_airport_id, arrival_airport_id
        FROM core.flights
        WHERE flight_number = ANY(%s)
        """,
        (flight_numbers,),
    ).fetchall()
    flights = {(row[1], row[3]): row for row in flight_rows}
    _require_all(flights, flight_keys, "seed flights")
    for row in desired:
        existing = flights[(row[1], row[3])]
        if (existing[1], existing[2], existing[4], existing[5]) != (
            row[1], row[2], row[4], row[5]
        ):
            raise RuntimeError(f"Existing flight {row[3]} conflicts with seed data")

    fare_rows = []
    for row in desired:
        flight = flights[(row[1], row[3])]
        cabin_economy = catalog["cabins"][(row[2], "Y")]
        cabin_business = catalog["cabins"][(row[2], "J")]
        fare_rows.extend(
            (
                (flight[0], row[2], cabin_economy, "ECO", "Economy", Decimal("89.00") + (row[0] % 8) * Decimal("10.00"), 180),
                (flight[0], row[2], cabin_business, "FLEX", "Business Flex", Decimal("299.00") + (row[0] % 10) * Decimal("25.00"), 36),
            )
        )
    conn.cursor().executemany(
        """
        INSERT INTO core.fare_classes
            (flight_id, aircraft_id, cabin_id, fare_code, fare_name, price, quota)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (flight_id, fare_code) DO NOTHING
        """,
        fare_rows,
    )
    fare_rows_by_key = conn.execute(
        """
        SELECT fare_class_id, flight_id, fare_code, price
        FROM core.fare_classes
        WHERE flight_id = ANY(%s)
          AND fare_code IN ('ECO', 'FLEX')
        """,
        ([flights[key][0] for key in flight_keys],),
    ).fetchall()
    fares = {
        (row[1], row[2]): (row[0], row[3])
        for row in fare_rows_by_key
    }
    _require_all(
        fares,
        [(flights[key][0], code) for key in flight_keys for code in ("ECO", "FLEX")],
        "seed fare classes",
    )
    return desired, flights, fares


def _seed_users_and_passengers(conn):
    user_rows = []
    for index in range(SEED_USER_COUNT):
        full_name = f"{FIRST_NAMES[index % len(FIRST_NAMES)]} {LAST_NAMES[(index * 3) % len(LAST_NAMES)]}"
        user_rows.append(
            (
                f"seed.user.{index:04d}@{DEMO_EMAIL_DOMAIN}",
                PASSWORD_HASH,
                full_name,
                f"+49-30-{1000000 + index:07d}",
            )
        )
    conn.cursor().executemany(
        """
        INSERT INTO core.users (email, password_hash, full_name, phone)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (email) DO NOTHING
        """,
        user_rows,
    )
    emails = [row[0] for row in user_rows]
    user_ids = _read_ids(
        conn,
        "SELECT email, user_id FROM core.users WHERE email = ANY(%s)",
        emails,
    )
    _require_all(user_ids, emails, "seed users")

    passengers = []
    current_year = date.today().year
    for index in range(SEED_PASSENGER_COUNT):
        user_id = user_ids[
            f"seed.user.{index % SEED_USER_COUNT:04d}@{DEMO_EMAIL_DOMAIN}"
        ]
        passengers.append(
            (
                user_id,
                FIRST_NAMES[(index * 5 + 2) % len(FIRST_NAMES)],
                LAST_NAMES[(index * 7 + 1) % len(LAST_NAMES)],
                date(current_year - 19 - index % 55, 1 + index % 12, 1 + index % 27),
                "passport",
                f"SDP{index:09d}",
                DOCUMENT_COUNTRIES[index % len(DOCUMENT_COUNTRIES)],
            )
        )
    conn.cursor().executemany(
        """
        INSERT INTO core.passengers (
            user_id, first_name, last_name, birth_date, document_type,
            document_number, issuing_country
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (document_type, document_number, issuing_country) DO NOTHING
        """,
        passengers,
    )
    documents = [row[5] for row in passengers]
    passenger_rows = conn.execute(
        """
        SELECT passenger_id, document_number, user_id
        FROM core.passengers
        WHERE document_number = ANY(%s)
        """,
        (documents,),
    ).fetchall()
    passenger_ids = {row[1]: row[0] for row in passenger_rows}
    _require_all(passenger_ids, documents, "seed passengers")
    passenger_owners = {row[1]: row[2] for row in passenger_rows}
    for row in passengers:
        if passenger_owners[row[5]] != row[0]:
            raise RuntimeError(f"Existing passenger document {row[5]} conflicts with seed data")
    return user_ids, passenger_ids


def run_seed(conn):
    with conn.transaction():
        catalog = ensure_catalog(conn)
        desired_flights, flights, fares = _seed_flights_and_fares(conn, catalog)
        user_ids, passenger_ids = _seed_users_and_passengers(conn)

        booking_rows = []
        ticket_rows = []
        references = []
        for index in range(SEED_FLIGHT_COUNT):
            flight = desired_flights[index]
            flight_id = flights[(flight[1], flight[3])][0]
            fare_code = "ECO" if index % 4 else "FLEX"
            fare_class_id, price = fares[(flight_id, fare_code)]
            user_id = user_ids[f"seed.user.{index:04d}@{DEMO_EMAIL_DOMAIN}"]
            booking_reference = f"SD-{index:06d}"
            references.append(booking_reference)
            booking_rows.append((user_id, booking_reference, "EUR"))

            passenger_indexes = [index]
            if index < SEED_PASSENGER_COUNT - SEED_FLIGHT_COUNT:
                passenger_indexes.append(index + SEED_FLIGHT_COUNT)
            for seat_index, passenger_index in enumerate(passenger_indexes):
                passenger_document = f"SDP{passenger_index:09d}"
                seat = f"{1 + index % 30}{string.ascii_uppercase[(index + seat_index) % 6]}"
                ticket_rows.append(
                    (
                        booking_reference,
                        flight_id,
                        passenger_ids[passenger_document],
                        fare_class_id,
                        seat,
                        price,
                    )
                )

        conn.cursor().executemany(
            """
            INSERT INTO core.bookings (user_id, booking_reference, currency)
            VALUES (%s, %s, %s)
            ON CONFLICT (booking_reference) DO NOTHING
            """,
            booking_rows,
        )
        booking_map = _read_ids(
            conn,
            "SELECT booking_reference, booking_id FROM core.bookings "
            "WHERE booking_reference = ANY(%s)",
            references,
        )
        _require_all(booking_map, references, "seed bookings")

        booking_owners = conn.execute(
            """
            SELECT booking_id, user_id, booking_reference
            FROM core.bookings
            WHERE booking_reference = ANY(%s)
            """,
            (references,),
        ).fetchall()
        expected_owners = {
            reference: user_ids[f"seed.user.{index:04d}@{DEMO_EMAIL_DOMAIN}"]
            for index, reference in enumerate(references)
        }
        for user_id, reference in ((row[1], row[2]) for row in booking_owners):
            if user_id != expected_owners[reference]:
                raise RuntimeError(f"Existing booking {reference} conflicts with seed data")

        ticket_values = [
            (
                booking_map[row[0]],
                row[1],
                row[2],
                row[3],
                row[4],
                row[5],
            )
            for row in ticket_rows
        ]
        existing_ticket_rows = conn.execute(
            """
            SELECT booking_id, flight_id, passenger_id, fare_class_id,
                   seat_number, price
            FROM core.tickets
            WHERE booking_id = ANY(%s)
            """,
            ([booking_map[reference] for reference in references],),
        ).fetchall()
        existing_ticket_keys = {
            (row[0], row[1], row[2])
            for row in existing_ticket_rows
        }
        expected_ticket_keys = {
            (row[0], row[1], row[2]): row[3:]
            for row in ticket_values
        }
        for row in existing_ticket_rows:
            if (row[3], row[4], row[5]) != expected_ticket_keys[(row[0], row[1], row[2])]:
                raise RuntimeError("An existing seed ticket conflicts with seed data")
        missing_ticket_values = [
            row for row in ticket_values
            if (row[0], row[1], row[2]) not in existing_ticket_keys
        ]
        if missing_ticket_values:
            non_pending = conn.execute(
                """
                SELECT booking_reference
                FROM core.bookings
                WHERE booking_id = ANY(%s)
                  AND status <> 'pending'
                """,
                ([row[0] for row in missing_ticket_values],),
            ).fetchall()
            if non_pending:
                raise RuntimeError(
                    "Cannot add missing seed tickets to non-pending bookings: "
                    + ", ".join(row[0] for row in non_pending[:5])
                )
        conn.cursor().executemany(
            """
            INSERT INTO core.tickets (
                booking_id, flight_id, passenger_id, fare_class_id,
                seat_number, price, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'booked')
            """,
            missing_ticket_values,
        )

        confirmed_references = []
        payment_rows = []
        for index, reference in enumerate(references):
            if index % 5 == 0:
                continue
            confirmed_references.append(reference)
            total = sum(
                (row[5] for row in ticket_rows if row[0] == reference),
                Decimal("0.00"),
            )
            payment_rows.append(
                (
                    booking_map[reference],
                    total,
                    f"SEED-PAY-{index:06d}",
                )
            )
        conn.cursor().executemany(
            """
            INSERT INTO core.payments (
                booking_id, payment_type, status, amount, currency,
                external_reference, completed_at
            )
            VALUES (%s, 'payment', 'succeeded', %s, 'EUR', %s, CURRENT_TIMESTAMP)
            ON CONFLICT (external_reference) DO NOTHING
            """,
            payment_rows,
        )
        conn.execute(
            """
            SELECT core.confirm_booking(booking_id)
            FROM core.bookings
            WHERE booking_reference = ANY(%s)
              AND status = 'pending'
            """,
            (confirmed_references,),
        ).fetchall()

    seed_registrations = catalog["seed_registrations"]
    seed_emails = [
        f"seed.user.{index:04d}@{DEMO_EMAIL_DOMAIN}"
        for index in range(SEED_USER_COUNT)
    ]
    seed_documents = [f"SDP{index:09d}" for index in range(SEED_PASSENGER_COUNT)]
    seed_references = [f"SD-{index:06d}" for index in range(SEED_FLIGHT_COUNT)]
    seed_payments = [
        f"SEED-PAY-{index:06d}"
        for index in range(SEED_FLIGHT_COUNT)
        if index % 5 != 0
    ]
    seed_aircraft_ids = [
        row[0]
        for row in conn.execute(
            "SELECT aircraft_id FROM core.aircraft WHERE registration = ANY(%s)",
            (seed_registrations,),
        ).fetchall()
    ]
    seed_flight_ids = [
        flights[(row[1], row[3])][0]
        for row in desired_flights
    ]
    seed_booking_ids = [
        row[0]
        for row in conn.execute(
            "SELECT booking_id FROM core.bookings WHERE booking_reference = ANY(%s)",
            (seed_references,),
        ).fetchall()
    ]
    count_queries = (
        ("airlines", "SELECT COUNT(*) FROM core.airlines WHERE iata_code = ANY(%s)", [row[0] for row in AIRLINES]),
        ("airports", "SELECT COUNT(*) FROM core.airports WHERE iata_code = ANY(%s)", [row[0] for row in AIRPORTS]),
        (
            "aircraft_types",
            "SELECT COUNT(*) FROM core.aircraft_types WHERE "
            + " OR ".join("(manufacturer = %s AND model = %s)" for _ in AIRCRAFT_TYPES),
            tuple(value for row in AIRCRAFT_TYPES for value in row[:2]),
        ),
        ("aircraft", "SELECT COUNT(*) FROM core.aircraft WHERE registration = ANY(%s)", seed_registrations),
        ("cabins", "SELECT COUNT(*) FROM core.cabins WHERE aircraft_id = ANY(%s) AND cabin_code IN ('Y', 'J')", seed_aircraft_ids),
        ("flights", "SELECT COUNT(*) FROM core.flights WHERE flight_id = ANY(%s)", seed_flight_ids),
        ("fare_classes", "SELECT COUNT(*) FROM core.fare_classes WHERE flight_id = ANY(%s) AND fare_code IN ('ECO', 'FLEX')", seed_flight_ids),
        ("users", "SELECT COUNT(*) FROM core.users WHERE email = ANY(%s)", seed_emails),
        ("passengers", "SELECT COUNT(*) FROM core.passengers WHERE document_number = ANY(%s)", seed_documents),
        ("bookings", "SELECT COUNT(*) FROM core.bookings WHERE booking_reference = ANY(%s)", seed_references),
        ("tickets", "SELECT COUNT(*) FROM core.tickets WHERE booking_id = ANY(%s)", seed_booking_ids),
        ("payments", "SELECT COUNT(*) FROM core.payments WHERE external_reference = ANY(%s)", seed_payments),
    )
    print("Initial seed is ready. Managed rows (also present after a repeat run):")
    for table_name, query, values in count_queries:
        parameters = values if isinstance(values, tuple) else (values,)
        print(f"  {table_name}: {conn.execute(query, parameters).fetchone()[0]}")


def _record_generated(conn, batch_id, table_name, ids):
    if table_name not in TRACKED_TABLES:
        raise ValueError(f"Unsupported generated table: {table_name}")
    unique_ids = sorted(set(ids))
    if unique_ids:
        conn.cursor().executemany(
            """
            INSERT INTO seed.generation_records (batch_id, table_name, record_id)
            VALUES (%s, %s, %s)
            ON CONFLICT (batch_id, table_name, record_id) DO NOTHING
            """,
            [(batch_id, table_name, record_id) for record_id in unique_ids],
        )


def _base36(value):
    alphabet = string.digits + string.ascii_uppercase
    if value == 0:
        return "0"
    result = []
    while value:
        value, remainder = divmod(value, 36)
        result.append(alphabet[remainder])
    return "".join(reversed(result))


def _new_generation_flight(conn, catalog, rng, tag, batch_index, batch_count):
    airline = AIRLINES[rng.randrange(len(AIRLINES))]
    airline_id = catalog["airlines"][airline[0]]
    aircraft_id = rng.choice(catalog["aircraft_by_airline"][airline_id])
    departure_index = rng.randrange(len(AIRPORTS))
    arrival_index = (departure_index + rng.randrange(1, len(AIRPORTS))) % len(AIRPORTS)
    now = datetime.now(timezone.utc)
    scheduled_departure = now.replace(
        hour=6 + batch_index % 14,
        minute=0,
        second=0,
        microsecond=0,
    ) + timedelta(days=30 + batch_index % 180)
    number_hash = hashlib.sha256(f"{tag}:{batch_index}".encode()).digest()
    flight_number = "G" + _base36(int.from_bytes(number_hash[:8], "big")).rjust(9, "0")[-9:]
    flight_id = conn.execute(
        """
        INSERT INTO core.flights (
            airline_id, aircraft_id, flight_number, departure_airport_id,
            arrival_airport_id, scheduled_departure, scheduled_arrival, status
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'scheduled')
        RETURNING flight_id
        """,
        (
            airline_id,
            aircraft_id,
            flight_number,
            catalog["airports"][AIRPORTS[departure_index][0]],
            catalog["airports"][AIRPORTS[arrival_index][0]],
            scheduled_departure,
            scheduled_departure + timedelta(hours=2 + batch_index % 5),
        ),
    ).fetchone()[0]
    cabin_id = catalog["cabins"][(aircraft_id, "Y")]
    fare_class_id = conn.execute(
        """
        INSERT INTO core.fare_classes (
            flight_id, aircraft_id, cabin_id, fare_code, fare_name, price, quota
        )
        VALUES (%s, %s, %s, 'LOAD', 'Load test economy', %s, %s)
        RETURNING fare_class_id
        """,
        (
            flight_id,
            aircraft_id,
            cabin_id,
            Decimal("75.00") + (batch_index % 30) * Decimal("5.00"),
            batch_count,
        ),
    ).fetchone()[0]
    return flight_id, fare_class_id, Decimal("75.00") + (batch_index % 30) * Decimal("5.00")


def run_generation(conn, requested_count, seed, batch_size):
    if requested_count <= 0 or requested_count > GENERATION_MAX_COUNT:
        raise ValueError(f"--count must be between 1 and {GENERATION_MAX_COUNT}")
    if batch_size <= 0 or batch_size > 5000:
        raise ValueError("--batch-size must be between 1 and 5000")

    tag = hashlib.sha256(f"{seed}:{requested_count}".encode()).hexdigest()[:8].upper()
    batch_key = f"scale-{seed}-{requested_count}"
    rng = random.Random(seed)
    user_count = max(1, min(requested_count, ceil(requested_count / 100)))

    with conn.transaction():
        catalog = ensure_catalog(conn)
        batch_id = conn.execute(
            """
            INSERT INTO seed.generation_batches
                (batch_key, random_seed, requested_count)
            VALUES (%s, %s, %s)
            RETURNING batch_id
            """,
            (batch_key, seed, requested_count),
        ).fetchone()[0]

    user_ids = []
    for user_start in range(0, user_count, USER_INSERT_BATCH_SIZE):
        user_rows = []
        for index in range(user_start, min(user_start + USER_INSERT_BATCH_SIZE, user_count)):
            user_rows.append(
                (
                    f"loadtest.{tag}.{index:08d}@{DEMO_EMAIL_DOMAIN}",
                    PASSWORD_HASH,
                    f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
                    f"+49-30-{2000000 + index:07d}",
                )
            )
        with conn.transaction():
            conn.cursor().executemany(
                """
                INSERT INTO core.users (email, password_hash, full_name, phone)
                VALUES (%s, %s, %s, %s)
                """,
                user_rows,
            )
            user_emails = [row[0] for row in user_rows]
            user_ids_by_email = _read_ids(
                conn,
                "SELECT email, user_id FROM core.users WHERE email = ANY(%s)",
                user_emails,
            )
            new_user_ids = [user_ids_by_email[email] for email in user_emails]
            _record_generated(conn, batch_id, "users", new_user_ids)
        user_ids.extend(new_user_ids)

    current_year = date.today().year
    batch_count = ceil(requested_count / batch_size)
    for batch_index, start in enumerate(range(0, requested_count, batch_size)):
        count = min(batch_size, requested_count - start)
        with conn.transaction():
            flight_id, fare_class_id, price = _new_generation_flight(
                conn, catalog, rng, tag, batch_index, count
            )
            _record_generated(conn, batch_id, "flights", [flight_id])
            _record_generated(conn, batch_id, "fare_classes", [fare_class_id])

            passenger_rows = []
            booking_rows = []
            payment_rows = []
            for offset in range(count):
                index = start + offset + 1
                first_name = rng.choice(FIRST_NAMES)
                last_name = rng.choice(LAST_NAMES)
                birth_year = current_year - rng.randint(18, 75)
                birth_month = rng.randint(1, 12)
                birth_day = rng.randint(1, 27)
                passenger_rows.append(
                    (
                        user_ids[(index - 1) % len(user_ids)],
                        first_name,
                        last_name,
                        date(birth_year, birth_month, birth_day),
                        "passport",
                        f"LG{tag}{index:08d}",
                        DOCUMENT_COUNTRIES[rng.randrange(len(DOCUMENT_COUNTRIES))],
                    )
                )
                booking_rows.append(
                    (
                        user_ids[(index - 1) % len(user_ids)],
                        f"LG-{tag}-{index:08d}",
                    )
                )

            conn.cursor().executemany(
                """
                INSERT INTO core.passengers (
                    user_id, first_name, last_name, birth_date, document_type,
                    document_number, issuing_country
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                passenger_rows,
            )
            document_numbers = [row[5] for row in passenger_rows]
            passenger_rows_by_doc = conn.execute(
                """
                SELECT passenger_id, document_number
                FROM core.passengers
                WHERE document_number = ANY(%s)
                """,
                (document_numbers,),
            ).fetchall()
            passenger_ids = {row[1]: row[0] for row in passenger_rows_by_doc}
            if len(passenger_ids) != count:
                raise RuntimeError("Could not resolve all generated passengers")
            _record_generated(conn, batch_id, "passengers", passenger_ids.values())

            conn.cursor().executemany(
                """
                INSERT INTO core.bookings (user_id, booking_reference, currency)
                VALUES (%s, %s, 'EUR')
                """,
                booking_rows,
            )
            booking_references = [row[1] for row in booking_rows]
            booking_rows_by_ref = conn.execute(
                """
                SELECT booking_id, booking_reference
                FROM core.bookings
                WHERE booking_reference = ANY(%s)
                """,
                (booking_references,),
            ).fetchall()
            booking_ids = {row[1]: row[0] for row in booking_rows_by_ref}
            if len(booking_ids) != count:
                raise RuntimeError("Could not resolve all generated bookings")
            _record_generated(conn, batch_id, "bookings", booking_ids.values())

            ticket_rows = []
            for offset, booking in enumerate(booking_rows):
                index = start + offset + 1
                booking_id = booking_ids[booking[1]]
                passenger_id = passenger_ids[f"LG{tag}{index:08d}"]
                ticket_rows.append((booking_id, flight_id, passenger_id, fare_class_id, price))
                payment_rows.append((booking_id, price, f"LOAD-{tag}-{index:08d}"))
            conn.cursor().executemany(
                """
                INSERT INTO core.tickets (
                    booking_id, flight_id, passenger_id, fare_class_id, price, status
                )
                VALUES (%s, %s, %s, %s, %s, 'booked')
                """,
                ticket_rows,
            )
            ticket_ids = [
                row[0]
                for row in conn.execute(
                    "SELECT ticket_id FROM core.tickets WHERE booking_id = ANY(%s)",
                    ([row[0] for row in ticket_rows],),
                ).fetchall()
            ]
            _record_generated(conn, batch_id, "tickets", ticket_ids)

            conn.cursor().executemany(
                """
                INSERT INTO core.payments (
                    booking_id, payment_type, status, amount, currency,
                    external_reference, completed_at
                )
                VALUES (%s, 'payment', 'succeeded', %s, 'EUR', %s, CURRENT_TIMESTAMP)
                """,
                payment_rows,
            )
            payment_ids = [
                row[0]
                for row in conn.execute(
                    "SELECT payment_id FROM core.payments WHERE booking_id = ANY(%s)",
                    ([row[0] for row in ticket_rows],),
                ).fetchall()
            ]
            _record_generated(conn, batch_id, "payments", payment_ids)

            conn.execute(
                """
                SELECT core.confirm_booking(booking_id)
                FROM core.bookings
                WHERE booking_id = ANY(%s)
                """,
                ([row[0] for row in ticket_rows],),
            ).fetchall()
        completed = min(start + count, requested_count)
        if completed == requested_count or (batch_index + 1) % max(
            1, 10_000 // batch_size
        ) == 0:
            print(f"Generated {completed:,}/{requested_count:,} bookings", flush=True)

    print(f"Generation completed: {batch_key} (seed={seed}, bookings={requested_count:,}).")
    print(f"Rows created: {user_count:,} users, {requested_count:,} passengers, "
          f"{requested_count:,} bookings, {requested_count:,} tickets, "
          f"{requested_count:,} payments, {batch_count:,} flights and fare classes.")


def clean_generated(conn, batch_key=None):
    with conn.transaction():
        if batch_key:
            batch_rows = conn.execute(
                "SELECT batch_id, batch_key FROM seed.generation_batches "
                "WHERE batch_key = %s",
                (batch_key,),
            ).fetchall()
        else:
            batch_rows = conn.execute(
                "SELECT batch_id, batch_key FROM seed.generation_batches "
                "ORDER BY batch_id"
            ).fetchall()
        batch_ids = [row[0] for row in batch_rows]
        if not batch_ids:
            print("No generated-data batches matched; nothing was deleted.")
            return

        print("Cleaning generated batches: " + ", ".join(row[1] for row in batch_rows))
        untracked_passengers = conn.execute(
            """
            SELECT COUNT(*)
            FROM core.passengers AS passenger
            JOIN seed.generation_records AS generated_user
              ON generated_user.table_name = 'users'
             AND generated_user.record_id = passenger.user_id
            WHERE generated_user.batch_id = ANY(%s)
              AND NOT EXISTS (
                  SELECT 1
                  FROM seed.generation_records AS generated_passenger
                  WHERE generated_passenger.batch_id = ANY(%s)
                    AND generated_passenger.table_name = 'passengers'
                    AND generated_passenger.record_id = passenger.passenger_id
              )
            """,
            (batch_ids, batch_ids),
        ).fetchone()[0]
        if untracked_passengers:
            raise RuntimeError(
                "Cleanup stopped: generated users have passengers outside the "
                "tracked generated batches"
            )

        deleted = {}
        delete_statements = (
            ("payments", "DELETE FROM core.payments WHERE payment_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'payments' AND batch_id = ANY(%s))"),
            ("tickets", "DELETE FROM core.tickets WHERE ticket_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'tickets' AND batch_id = ANY(%s))"),
            ("bookings", "DELETE FROM core.bookings WHERE booking_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'bookings' AND batch_id = ANY(%s))"),
            ("passengers", "DELETE FROM core.passengers WHERE passenger_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'passengers' AND batch_id = ANY(%s))"),
            ("users", "DELETE FROM core.users WHERE user_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'users' AND batch_id = ANY(%s))"),
            ("fare_classes", "DELETE FROM core.fare_classes WHERE fare_class_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'fare_classes' AND batch_id = ANY(%s))"),
            ("flights", "DELETE FROM core.flights WHERE flight_id IN "
             "(SELECT record_id FROM seed.generation_records WHERE table_name = 'flights' AND batch_id = ANY(%s))"),
        )
        for table_name, statement in delete_statements:
            cursor = conn.execute(statement, (batch_ids,))
            deleted[table_name] = cursor.rowcount

        conn.execute(
            """
            DELETE FROM audit.audit_log AS audit_row
            WHERE audit_row.schema_name = 'core'
              AND audit_row.table_name IN ('bookings', 'tickets', 'payments', 'flights')
              AND EXISTS (
                  SELECT 1
                  FROM seed.generation_records AS generated
                  WHERE generated.batch_id = ANY(%s)
                    AND generated.table_name = audit_row.table_name
                    AND generated.record_id = audit_row.record_id
              )
            """,
            (batch_ids,),
        )
        conn.execute(
            "DELETE FROM seed.generation_batches WHERE batch_id = ANY(%s)",
            (batch_ids,),
        )

    print("Deleted generated rows:")
    for table_name in TRACKED_TABLES:
        print(f"  {table_name}: {deleted.get(table_name, 0)}")


def main():
    parser = argparse.ArgumentParser(
        description="Create deterministic Airline Booking seed or load-test data."
    )
    parser.add_argument(
        "--mode",
        choices=("seed", "generate", "cleanup"),
        default="seed",
        help="seed initial data, generate a scale batch, or clean tracked scale batches",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=100_000,
        help="number of bookings for --mode generate (default: 100000)",
    )
    parser.add_argument("--seed", type=int, default=20261217, help="fixed random seed")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=GENERATION_BATCH_SIZE,
        help=f"bookings per insert transaction (default: {GENERATION_BATCH_SIZE})",
    )
    parser.add_argument(
        "--batch-key",
        help="clean only this scale batch; cleanup without a key removes all tracked scale batches",
    )
    args = parser.parse_args()

    load_dotenv()
    database_url = os.environ.get("OWNER_DATABASE_URL")
    if not database_url:
        raise RuntimeError("OWNER_DATABASE_URL must be configured")

    with psycopg.connect(database_url, autocommit=True) as conn:
        if args.mode == "seed":
            run_seed(conn)
        elif conn.execute(
            "SELECT to_regclass('seed.generation_batches')"
        ).fetchone()[0] is None:
            raise RuntimeError(
                "Seed tracking tables are missing; apply migrations with scripts/migrate.py first"
            )
        elif args.mode == "generate":
            run_generation(conn, args.count, args.seed, args.batch_size)
        else:
            clean_generated(conn, args.batch_key)


if __name__ == "__main__":
    main()
