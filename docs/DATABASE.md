# Database

The backend selects PostgreSQL/PostGIS when `DATABASE_URL` starts with `postgresql://` or `postgresql+psycopg://`. Without a URL it uses the local SQLite demo database. Backend selection and data classification are independent. The bundled boundary and assets remain illustrative, scenarios remain simulated, and submitted incidents remain unverified.

Psycopg 3 connects as the configured application role. Startup takes a transaction advisory lock and applies pending SQL migrations in filename order. Applied names are recorded in `sentinel_schema_migrations`. Migration changes and demo seeding commit together. The role needs permission to create objects in the application schema. Install PostGIS in the database before startup using an authorized database administrator. The app does not silently switch to SQLite when PostgreSQL fails.

`GET /api/health` reports the selected driver, connection status, PostGIS version, and PostgreSQL role and database when connected. A database failure returns HTTP 503 if the API is already running. A failed database startup prevents the API from starting.

The migration creates geometry columns with SRID 4326 and GIST indexes. Infrastructure proximity uses geography distance in metres and an expression GIST index on the geography cast. Spatial queries return proximity matches, and the associated hazard points remain illustrative.

Integration tests create and remove uniquely named schemas in a test database. Set `POSTGIS_TEST_DATABASE_URL` to a PostgreSQL test connection with PostGIS installed and permission to create schemas. The tests require a non-superuser role. Never point the test URL at a database where creating temporary schemas is prohibited.
