#!/bin/sh
# Runs once, on first start of an empty volume. Creates the read-only role the
# query path uses. Tables are created later by Alembic (as the admin user), so we
# also set default privileges so every future table is readable by the reader.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
  CREATE ROLE ${POSTGRES_RO_USER} WITH LOGIN PASSWORD '${POSTGRES_RO_PASSWORD}';
  ALTER ROLE ${POSTGRES_RO_USER} SET default_transaction_read_only = on;
  ALTER ROLE ${POSTGRES_RO_USER} SET statement_timeout = '5s';
  GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO ${POSTGRES_RO_USER};
  GRANT USAGE ON SCHEMA public TO ${POSTGRES_RO_USER};
  ALTER DEFAULT PRIVILEGES FOR ROLE ${POSTGRES_USER} IN SCHEMA public
    GRANT SELECT ON TABLES TO ${POSTGRES_RO_USER};
EOSQL
