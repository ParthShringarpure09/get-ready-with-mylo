#!/bin/bash
set -euo pipefail

echo "Creating isolated mylo_test_db for migration and destructive tests..."

APP_PASSWORD="$(cat /run/secrets/mylo_app_password)"
MIGRATOR_PASSWORD="$(cat /run/secrets/mylo_migrator_password)"

# CREATE DATABASE cannot run inside the same multi-statement block as
# statements that connect to the new database, so it gets its own psql call.
psql \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --set ON_ERROR_STOP=1 \
  -c "CREATE DATABASE mylo_test_db OWNER $POSTGRES_USER;"

# Mirror the role/schema/extension bootstrap from 01-create-roles.sh, scoped
# to mylo_test_db. Roles are cluster-wide (already created by
# 01-create-roles.sh); only the per-database schema, extension and grants
# need to be repeated here.
psql \
  --username "$POSTGRES_USER" \
  --dbname mylo_test_db \
  --set ON_ERROR_STOP=1 \
  --set app_password="$APP_PASSWORD" \
  --set migrator_password="$MIGRATOR_PASSWORD" <<'SQL'

CREATE SCHEMA app AUTHORIZATION mylo_migrator;

CREATE EXTENSION IF NOT EXISTS vector SCHEMA app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

GRANT CONNECT ON DATABASE mylo_test_db TO mylo_app;
GRANT CONNECT ON DATABASE mylo_test_db TO mylo_migrator;

GRANT USAGE ON SCHEMA app TO mylo_app;

GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA app
    TO mylo_app;

GRANT USAGE, SELECT, UPDATE
    ON ALL SEQUENCES IN SCHEMA app
    TO mylo_app;

ALTER DEFAULT PRIVILEGES
    FOR ROLE mylo_migrator
    IN SCHEMA app
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO mylo_app;

ALTER DEFAULT PRIVILEGES
    FOR ROLE mylo_migrator
    IN SCHEMA app
    GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO mylo_app;

SQL

echo "mylo_test_db created and bootstrapped successfully."
