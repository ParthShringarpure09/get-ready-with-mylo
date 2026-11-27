
#!/bin/bash
set -euo pipefail

echo "Initialising Mylo PostgreSQL roles and schema..."

APP_PASSWORD="$(cat /run/secrets/mylo_app_password)"
MIGRATOR_PASSWORD="$(cat /run/secrets/mylo_migrator_password)"

psql \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --set ON_ERROR_STOP=1 \
  --set app_password="$APP_PASSWORD" \
  --set migrator_password="$MIGRATOR_PASSWORD" <<'SQL'

CREATE ROLE mylo_migrator
    LOGIN
    PASSWORD :'migrator_password';

CREATE ROLE mylo_app
    LOGIN
    PASSWORD :'app_password';

CREATE SCHEMA app AUTHORIZATION mylo_migrator;

CREATE EXTENSION IF NOT EXISTS vector SCHEMA app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

GRANT CONNECT ON DATABASE mylo_db TO mylo_app;
GRANT CONNECT ON DATABASE mylo_db TO mylo_migrator;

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

echo "Mylo database roles and schema created successfully."
