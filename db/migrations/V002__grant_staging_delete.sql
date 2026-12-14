BEGIN;

GRANT DELETE ON TABLE staging.import_batches TO app_user;

COMMIT;
