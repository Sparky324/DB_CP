BEGIN;

CREATE SCHEMA IF NOT EXISTS seed AUTHORIZATION owner;

CREATE TABLE seed.generation_batches (
    batch_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_key VARCHAR(100) NOT NULL UNIQUE,
    random_seed BIGINT NOT NULL,
    requested_count BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_generation_batches_count CHECK (requested_count > 0)
);

CREATE TABLE seed.generation_records (
    batch_id BIGINT NOT NULL,
    table_name VARCHAR(30) NOT NULL,
    record_id BIGINT NOT NULL,
    PRIMARY KEY (batch_id, table_name, record_id),
    CONSTRAINT fk_generation_records_batch
        FOREIGN KEY (batch_id)
        REFERENCES seed.generation_batches(batch_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT chk_generation_records_table
        CHECK (
            table_name IN (
                'users',
                'passengers',
                'bookings',
                'tickets',
                'payments',
                'flights',
                'fare_classes'
            )
        )
);

CREATE INDEX idx_generation_records_table_record
    ON seed.generation_records(table_name, record_id);

COMMIT;
