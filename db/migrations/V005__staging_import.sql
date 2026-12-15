CREATE TABLE staging.import_rows (
    import_row_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    row_number INTEGER NOT NULL,
    raw_data JSONB NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    processed_at TIMESTAMPTZ,
    CONSTRAINT fk_import_rows_batch
        FOREIGN KEY (batch_id)
        REFERENCES staging.import_batches(batch_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT uq_import_rows_batch_number
        UNIQUE (batch_id, row_number),
    CONSTRAINT chk_import_rows_number
        CHECK (row_number > 0),
    CONSTRAINT chk_import_rows_status
        CHECK (status IN ('pending', 'imported', 'failed'))
);


CREATE INDEX idx_import_rows_batch_status
    ON staging.import_rows(batch_id, status);


CREATE OR REPLACE FUNCTION staging.process_airport_import(p_batch_id BIGINT)
RETURNS TABLE (
    total_rows INTEGER,
    successful_rows INTEGER,
    failed_rows INTEGER
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, staging, core
AS $$
DECLARE
    v_batch staging.import_batches%ROWTYPE;
    v_row staging.import_rows%ROWTYPE;
    v_iata_code TEXT;
    v_icao_code TEXT;
    v_name TEXT;
    v_city TEXT;
    v_country TEXT;
    v_timezone TEXT;
    v_error_message TEXT;
    v_total_rows INTEGER;
    v_successful_rows INTEGER;
    v_failed_rows INTEGER;
BEGIN
    SELECT *
    INTO v_batch
    FROM staging.import_batches
    WHERE batch_id = p_batch_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Import batch % does not exist', p_batch_id;
    END IF;

    IF v_batch.status <> 'created' THEN
        RAISE EXCEPTION 'Import batch % is not in created status', p_batch_id;
    END IF;

    UPDATE staging.import_batches
    SET status = 'processing'
    WHERE batch_id = p_batch_id;

    FOR v_row IN
        SELECT *
        FROM staging.import_rows
        WHERE batch_id = p_batch_id
          AND status = 'pending'
        ORDER BY row_number
        FOR UPDATE
    LOOP
        BEGIN
            v_iata_code := upper(btrim(v_row.raw_data ->> 'iata_code'));
            v_icao_code := NULLIF(
                upper(btrim(v_row.raw_data ->> 'icao_code')),
                ''
            );
            v_name := NULLIF(btrim(v_row.raw_data ->> 'name'), '');
            v_city := NULLIF(btrim(v_row.raw_data ->> 'city'), '');
            v_country := NULLIF(btrim(v_row.raw_data ->> 'country'), '');
            v_timezone := NULLIF(btrim(v_row.raw_data ->> 'timezone'), '');

            IF v_iata_code IS NULL
               OR v_name IS NULL
               OR v_city IS NULL
               OR v_country IS NULL
               OR v_timezone IS NULL THEN
                RAISE EXCEPTION 'Required airport fields are missing';
            END IF;

            INSERT INTO core.airports (
                iata_code,
                icao_code,
                name,
                city,
                country,
                timezone
            )
            VALUES (
                v_iata_code,
                v_icao_code,
                v_name,
                v_city,
                v_country,
                v_timezone
            );

            UPDATE staging.import_rows
            SET status = 'imported',
                processed_at = CURRENT_TIMESTAMP
            WHERE import_row_id = v_row.import_row_id;

        EXCEPTION WHEN OTHERS THEN
            GET STACKED DIAGNOSTICS
                v_error_message = MESSAGE_TEXT;

            UPDATE staging.import_rows
            SET status = 'failed',
                processed_at = CURRENT_TIMESTAMP
            WHERE import_row_id = v_row.import_row_id;

            INSERT INTO staging.import_errors (
                batch_id,
                row_number,
                error_message,
                raw_data
            )
            VALUES (
                p_batch_id,
                v_row.row_number,
                v_error_message,
                v_row.raw_data
            );
        END;
    END LOOP;

    SELECT
        COUNT(*),
        COUNT(*) FILTER (WHERE status = 'imported'),
        COUNT(*) FILTER (WHERE status = 'failed')
    INTO
        v_total_rows,
        v_successful_rows,
        v_failed_rows
    FROM staging.import_rows
    WHERE batch_id = p_batch_id;

    UPDATE staging.import_batches
    SET status = 'completed',
        finished_at = CURRENT_TIMESTAMP,
        total_rows = v_total_rows,
        successful_rows = v_successful_rows,
        failed_rows = v_failed_rows
    WHERE batch_id = p_batch_id;

    RETURN QUERY
    SELECT
        v_total_rows,
        v_successful_rows,
        v_failed_rows;
END;
$$;


GRANT SELECT, INSERT, UPDATE
    ON staging.import_rows TO app_user;

GRANT EXECUTE
    ON FUNCTION staging.process_airport_import(BIGINT) TO app_user;