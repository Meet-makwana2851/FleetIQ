-- Local development only. The API connects as a non-superuser so PostgreSQL
-- row-level security policies are enforced even when the application owns tables.
CREATE ROLE fleetiq WITH LOGIN PASSWORD 'fleetiq' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT ALL PRIVILEGES ON DATABASE fleetiq TO fleetiq;
ALTER DATABASE fleetiq OWNER TO fleetiq;
