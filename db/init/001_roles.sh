#!/bin/bash
set -e

psql \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    -v app_user="$APP_DB_USER" \
    -v app_password="$APP_DB_PASSWORD" \
    -v owner_user="$OWNER_DB_USER" \
    -v owner_password="$OWNER_DB_PASSWORD" \
    -v database_name="$POSTGRES_DB" \
    <<'SQL'
CREATE ROLE :"owner_user" LOGIN PASSWORD :'owner_password';
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';

GRANT CONNECT ON DATABASE :"database_name" TO :"owner_user";
GRANT CREATE ON DATABASE :"database_name" TO :"owner_user";

GRANT CONNECT ON DATABASE :"database_name" TO :"app_user";

GRANT CREATE ON SCHEMA public TO :"owner_user";
SQL