
BEGIN;

CREATE SCHEMA IF NOT EXISTS core AUTHORIZATION owner;
CREATE SCHEMA IF NOT EXISTS audit AUTHORIZATION owner;
CREATE SCHEMA IF NOT EXISTS staging AUTHORIZATION owner;

CREATE TABLE core.airlines (
    airline_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    iata_code CHAR(2) NOT NULL UNIQUE,
    icao_code CHAR(3) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    country VARCHAR(100) NOT NULL,
    CONSTRAINT chk_airlines_iata CHECK (iata_code ~ '^[A-Z]{2}$'),
    CONSTRAINT chk_airlines_icao CHECK (icao_code ~ '^[A-Z]{3}$')
);

CREATE TABLE core.airports (
    airport_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    iata_code CHAR(3) NOT NULL UNIQUE,
    icao_code CHAR(4) UNIQUE,
    name VARCHAR(200) NOT NULL,
    city VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL,
    timezone VARCHAR(100) NOT NULL,
    CONSTRAINT chk_airports_iata CHECK (iata_code ~ '^[A-Z]{3}$'),
    CONSTRAINT chk_airports_icao CHECK (
        icao_code IS NULL OR icao_code ~ '^[A-Z]{4}$'
    )
);

CREATE TABLE core.aircraft_types (
    aircraft_type_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manufacturer VARCHAR(100) NOT NULL,
    model VARCHAR(100) NOT NULL,
    description TEXT,
    UNIQUE (manufacturer, model)
);

CREATE TABLE core.aircraft (
    aircraft_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    airline_id BIGINT NOT NULL,
    aircraft_type_id BIGINT NOT NULL,
    registration VARCHAR(20) NOT NULL UNIQUE,
    manufacture_year SMALLINT,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    CONSTRAINT fk_aircraft_airline
        FOREIGN KEY (airline_id)
        REFERENCES core.airlines(airline_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_aircraft_type
        FOREIGN KEY (aircraft_type_id)
        REFERENCES core.aircraft_types(aircraft_type_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_aircraft_year
        CHECK (
            manufacture_year IS NULL
            OR manufacture_year BETWEEN 1950 AND 2100
        ),
    CONSTRAINT chk_aircraft_status
        CHECK (status IN ('active', 'maintenance', 'retired')),
    UNIQUE (aircraft_id, airline_id)
);

CREATE TABLE core.cabins (
    cabin_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    aircraft_id BIGINT NOT NULL,
    cabin_code VARCHAR(20) NOT NULL,
    cabin_name VARCHAR(50) NOT NULL,
    seat_count INTEGER NOT NULL,
    UNIQUE (aircraft_id, cabin_code),
    UNIQUE (cabin_id, aircraft_id),
    CONSTRAINT fk_cabins_aircraft
        FOREIGN KEY (aircraft_id)
        REFERENCES core.aircraft(aircraft_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_cabins_seat_count CHECK (seat_count > 0)
);

CREATE TABLE core.flights (
    flight_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    airline_id BIGINT NOT NULL,
    aircraft_id BIGINT NOT NULL,
    flight_number VARCHAR(10) NOT NULL,
    departure_airport_id BIGINT NOT NULL,
    arrival_airport_id BIGINT NOT NULL,
    scheduled_departure TIMESTAMPTZ NOT NULL,
    scheduled_arrival TIMESTAMPTZ NOT NULL,
    actual_departure TIMESTAMPTZ,
    actual_arrival TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL DEFAULT 'scheduled',
    UNIQUE (airline_id, flight_number, scheduled_departure),
    UNIQUE (flight_id, aircraft_id),
    CONSTRAINT fk_flights_aircraft_airline
        FOREIGN KEY (aircraft_id, airline_id)
        REFERENCES core.aircraft(aircraft_id, airline_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_flights_departure
        FOREIGN KEY (departure_airport_id)
        REFERENCES core.airports(airport_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_flights_arrival
        FOREIGN KEY (arrival_airport_id)
        REFERENCES core.airports(airport_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_flights_airports
        CHECK (departure_airport_id <> arrival_airport_id),
    CONSTRAINT chk_flights_schedule
        CHECK (scheduled_arrival > scheduled_departure),
    CONSTRAINT chk_flights_actual
        CHECK (
            actual_departure IS NULL
            OR actual_arrival IS NULL
            OR actual_arrival >= actual_departure
        ),
    CONSTRAINT chk_flights_status
        CHECK (
            status IN (
                'scheduled',
                'boarding',
                'departed',
                'arrived',
                'cancelled',
                'delayed'
            )
        )
);

CREATE TABLE core.fare_classes (
    fare_class_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    flight_id BIGINT NOT NULL,
    aircraft_id BIGINT NOT NULL,
    cabin_id BIGINT NOT NULL,
    fare_code VARCHAR(20) NOT NULL,
    fare_name VARCHAR(100) NOT NULL,
    price NUMERIC(12, 2) NOT NULL,
    quota INTEGER NOT NULL,
    UNIQUE (flight_id, fare_code),
    UNIQUE (fare_class_id, flight_id),
    CONSTRAINT fk_fare_classes_flight
        FOREIGN KEY (flight_id, aircraft_id)
        REFERENCES core.flights(flight_id, aircraft_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_fare_classes_cabin
        FOREIGN KEY (cabin_id, aircraft_id)
        REFERENCES core.cabins(cabin_id, aircraft_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_fare_classes_price CHECK (price > 0),
    CONSTRAINT chk_fare_classes_quota CHECK (quota > 0)
);

CREATE TABLE core.users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(200) NOT NULL,
    phone VARCHAR(30),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    CONSTRAINT chk_users_status
        CHECK (status IN ('active', 'blocked'))
);

CREATE TABLE core.passengers (
    passenger_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    birth_date DATE NOT NULL,
    document_type VARCHAR(30) NOT NULL,
    document_number VARCHAR(50) NOT NULL,
    issuing_country VARCHAR(100) NOT NULL,
    CONSTRAINT fk_passengers_user
        FOREIGN KEY (user_id)
        REFERENCES core.users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT uq_passengers_document
        UNIQUE (document_type, document_number, issuing_country)
);

CREATE TABLE core.bookings (
    booking_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL,
    booking_reference VARCHAR(20) NOT NULL UNIQUE,
    status VARCHAR(30) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ,
    total_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    currency CHAR(3) NOT NULL DEFAULT 'EUR',
    CONSTRAINT fk_bookings_user
        FOREIGN KEY (user_id)
        REFERENCES core.users(user_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_bookings_status
        CHECK (
            status IN (
                'pending',
                'confirmed',
                'cancelled',
                'expired',
                'partially_refunded',
                'refunded'
            )
        ),
    CONSTRAINT chk_bookings_amount CHECK (total_amount >= 0),
    CONSTRAINT chk_bookings_expiration
        CHECK (expires_at IS NULL OR expires_at > created_at)
);

CREATE TABLE core.tickets (
    ticket_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL,
    flight_id BIGINT NOT NULL,
    passenger_id BIGINT NOT NULL,
    fare_class_id BIGINT NOT NULL,
    seat_number VARCHAR(10),
    price NUMERIC(12, 2) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'booked',
    issued_at TIMESTAMPTZ,
    UNIQUE (booking_id, flight_id, passenger_id),
    CONSTRAINT fk_tickets_booking
        FOREIGN KEY (booking_id)
        REFERENCES core.bookings(booking_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_tickets_flight
        FOREIGN KEY (flight_id)
        REFERENCES core.flights(flight_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_tickets_passenger
        FOREIGN KEY (passenger_id)
        REFERENCES core.passengers(passenger_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_tickets_fare_class
        FOREIGN KEY (fare_class_id, flight_id)
        REFERENCES core.fare_classes(fare_class_id, flight_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_tickets_price CHECK (price > 0),
    CONSTRAINT chk_tickets_status
        CHECK (
            status IN (
                'booked',
                'issued',
                'checked_in',
                'cancelled',
                'refunded'
            )
        )
);

CREATE TABLE core.payments (
    payment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL,
    payment_type VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    amount NUMERIC(12, 2) NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'EUR',
    external_reference VARCHAR(255) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMPTZ,
    CONSTRAINT fk_payments_booking
        FOREIGN KEY (booking_id)
        REFERENCES core.bookings(booking_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_payments_type
        CHECK (payment_type IN ('payment', 'refund')),
    CONSTRAINT chk_payments_status
        CHECK (status IN ('pending', 'succeeded', 'failed', 'cancelled')),
    CONSTRAINT chk_payments_amount CHECK (amount > 0),
    CONSTRAINT chk_payments_completed
        CHECK (completed_at IS NULL OR completed_at >= created_at)
);

CREATE TABLE core.boarding_passes (
    boarding_pass_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticket_id BIGINT NOT NULL UNIQUE,
    boarding_group VARCHAR(10),
    gate VARCHAR(10),
    issued_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(20) NOT NULL DEFAULT 'issued',
    CONSTRAINT fk_boarding_passes_ticket
        FOREIGN KEY (ticket_id)
        REFERENCES core.tickets(ticket_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_boarding_passes_status
        CHECK (status IN ('issued', 'used', 'cancelled'))
);

CREATE UNIQUE INDEX uq_tickets_flight_seat
    ON core.tickets(flight_id, seat_number)
    WHERE seat_number IS NOT NULL
      AND status NOT IN ('cancelled', 'refunded');

CREATE INDEX idx_flights_route_departure
    ON core.flights(
        departure_airport_id,
        arrival_airport_id,
        scheduled_departure
    );

CREATE INDEX idx_flights_status_departure
    ON core.flights(status, scheduled_departure);

CREATE INDEX idx_aircraft_airline
    ON core.aircraft(airline_id);

CREATE INDEX idx_cabins_aircraft
    ON core.cabins(aircraft_id);

CREATE INDEX idx_fare_classes_flight
    ON core.fare_classes(flight_id);

CREATE INDEX idx_passengers_user
    ON core.passengers(user_id);

CREATE INDEX idx_bookings_user_created
    ON core.bookings(user_id, created_at DESC);

CREATE INDEX idx_tickets_booking
    ON core.tickets(booking_id);

CREATE INDEX idx_tickets_passenger
    ON core.tickets(passenger_id);

CREATE INDEX idx_tickets_fare_class
    ON core.tickets(fare_class_id);

CREATE INDEX idx_payments_booking
    ON core.payments(booking_id);

CREATE TABLE audit.audit_log (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    schema_name VARCHAR(100) NOT NULL,
    table_name VARCHAR(100) NOT NULL,
    record_id BIGINT NOT NULL,
    operation VARCHAR(10) NOT NULL,
    old_data JSONB,
    new_data JSONB,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    changed_by VARCHAR(255) NOT NULL DEFAULT CURRENT_USER,
    CONSTRAINT chk_audit_operation
        CHECK (operation IN ('INSERT', 'UPDATE', 'DELETE'))
);

CREATE INDEX idx_audit_table_record
    ON audit.audit_log(schema_name, table_name, record_id);

CREATE INDEX idx_audit_changed_at
    ON audit.audit_log(changed_at);

CREATE TABLE staging.import_batches (
    batch_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_name VARCHAR(255) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'created',
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ,
    total_rows INTEGER NOT NULL DEFAULT 0,
    successful_rows INTEGER NOT NULL DEFAULT 0,
    failed_rows INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT chk_import_batches_status
        CHECK (status IN ('created', 'processing', 'completed', 'failed')),
    CONSTRAINT chk_import_batches_counts
        CHECK (
            total_rows >= 0
            AND successful_rows >= 0
            AND failed_rows >= 0
            AND successful_rows + failed_rows <= total_rows
        )
);

CREATE TABLE staging.import_errors (
    error_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    row_number INTEGER NOT NULL,
    error_message TEXT NOT NULL,
    raw_data JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_import_errors_batch
        FOREIGN KEY (batch_id)
        REFERENCES staging.import_batches(batch_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT chk_import_errors_row CHECK (row_number > 0)
);

GRANT USAGE ON SCHEMA core TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA core TO app_user;
GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA core TO app_user;

GRANT USAGE ON SCHEMA audit TO app_user;
GRANT SELECT ON audit.audit_log TO app_user;

GRANT USAGE ON SCHEMA staging TO app_user;
GRANT SELECT, INSERT, UPDATE
    ON ALL TABLES IN SCHEMA staging TO app_user;
GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA staging TO app_user;

ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA core
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA core
    GRANT USAGE, SELECT ON SEQUENCES TO app_user;

ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA audit
    GRANT SELECT ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA audit
    GRANT USAGE, SELECT ON SEQUENCES TO app_user;

ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA staging
    GRANT SELECT, INSERT, UPDATE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA staging
    GRANT USAGE, SELECT ON SEQUENCES TO app_user;

COMMIT;