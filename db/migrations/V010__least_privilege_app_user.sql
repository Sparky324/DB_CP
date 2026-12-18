BEGIN;

REVOKE DELETE
    ON core.users, core.bookings, core.tickets, core.payments,
       core.boarding_passes
    FROM app_user;
REVOKE UPDATE
    ON core.users, core.payments
    FROM app_user;
REVOKE INSERT, DELETE
    ON core.boarding_passes
    FROM app_user;

REVOKE INSERT, UPDATE, DELETE
    ON core.v_booking_details,
       core.v_flight_availability,
       core.v_flight_load,
       core.v_route_popularity,
       core.v_airline_revenue,
       core.v_booking_statistics
    FROM app_user;

REVOKE ALL PRIVILEGES ON SCHEMA audit FROM app_user;
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA audit FROM app_user;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA audit FROM app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA audit
    REVOKE ALL PRIVILEGES ON TABLES FROM app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA audit
    REVOKE ALL PRIVILEGES ON SEQUENCES FROM app_user;

REVOKE DELETE ON staging.import_batches FROM app_user;
REVOKE ALL PRIVILEGES ON staging.import_errors FROM app_user;
REVOKE ALL PRIVILEGES ON SEQUENCE staging.import_errors_error_id_seq
    FROM app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA staging
    REVOKE SELECT, INSERT, UPDATE ON TABLES FROM app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA staging
    REVOKE USAGE, SELECT ON SEQUENCES FROM app_user;

REVOKE SELECT ON ALL SEQUENCES IN SCHEMA core FROM app_user;
REVOKE SELECT ON ALL SEQUENCES IN SCHEMA staging FROM app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA core
    REVOKE DELETE ON TABLES FROM app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA core
    REVOKE SELECT ON SEQUENCES FROM app_user;

COMMIT;
