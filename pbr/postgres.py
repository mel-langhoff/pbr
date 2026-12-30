"""Persistent private PostgreSQL storage for PBR's small hosted beta.

The database is accessed only by the Python server. It is not exposed through
Supabase's public Data API. Use the transaction pooler for serverless requests.
"""
import contextlib
from .store import Store, SCHEMA, DatabaseUnavailable

SCHEMA_NAME = "pbr_private"
# Serialize the short write transactions that compare revisions or rate limits.
# Transaction-scoped advisory locking also works through transaction poolers.
WRITE_LOCK = 874932710403

class PostgresConnection:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        # Existing application SQL is constant and parameterized. Its only
        # question marks are DB-API placeholders, never user-supplied SQL.
        if sql == "BEGIN IMMEDIATE":
            return self.raw.execute("SELECT pg_advisory_xact_lock(%s)", (WRITE_LOCK,))
        return self.raw.execute(sql.replace("?", "%s"), params)

class PostgresStore(Store):
    def __init__(self, url, *, hosted=False):
        # Don't connect at import/build time. Don't create a local database.
        try:
            import psycopg
            from psycopg.conninfo import conninfo_to_dict
        except ImportError:
            raise DatabaseUnavailable("Install the PostgreSQL driver with pip install -r requirements.txt.") from None
        try:
            if not url.startswith(("postgresql://", "postgres://")):
                raise ValueError("Use a PostgreSQL connection URL.")
            from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

            parts = urlsplit(url)
            query = [
                (key, value)
                for key, value in parse_qsl(parts.query, keep_blank_values=True)
                if key.lower() not in (
                    "pgbouncer",
                    "connection_limit",
                    "pool_timeout",
                    "schema",
                    "statement_cache_size"
                )
            ]

            url = urlunsplit(parts._replace(query=urlencode(query)))
            params = conninfo_to_dict(url)
            mode = params.get("sslmode", "require")
            local = params.get("host") in ("localhost", "127.0.0.1", "::1") or str(params.get("host", "")).startswith("/")
            if mode not in ("require", "verify-ca", "verify-full") and (hosted or not local):
                raise ValueError("Use TLS for the hosted database.")
            self.sslmode = mode
            self.url = url
        except (ValueError, psycopg.Error) as exc:
            print("PBR VALIDATION ERROR TYPE:", type(exc).__name__, flush=True)
            print("PBR URL PREFIX VALID:", url.startswith(("postgresql://", "postgres://")), flush=True)
            print("PBR TLS MODE:", locals().get("mode", "not parsed"), flush=True)
            raise DatabaseUnavailable("PostgreSQL configuration is invalid.") from None

    @contextlib.contextmanager
    def raw_connect(self):
        import psycopg
        from psycopg.rows import dict_row
        try:
            # No prepared statements: compatible with Supabase transaction pooling.
            with psycopg.connect(self.url, row_factory=dict_row,
                                 connect_timeout=8, sslmode=self.sslmode,
                                 prepare_threshold=None) as db:
                yield db
        except psycopg.errors.UniqueViolation:
            import sqlite3
            raise sqlite3.IntegrityError("A record with that identifier already exists.") from None
        except psycopg.Error:
            # Never expose the DSN, credential or raw PostgreSQL errors to clients.
            raise DatabaseUnavailable("Database unavailable. Check its configuration and initialization.") from None

    @contextlib.contextmanager
    def connect(self):
        with self.raw_connect() as db:
            db.execute("SET LOCAL search_path TO pbr_private, pg_catalog")
            yield PostgresConnection(db)

    def initialize(self):
        # This is run by the provisioning CLI, never by a public web endpoint.
        with self.raw_connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(%s)", (WRITE_LOCK,))
            db.execute("CREATE SCHEMA IF NOT EXISTS pbr_private")
            db.execute("REVOKE ALL ON SCHEMA pbr_private FROM PUBLIC")
            db.execute("SET LOCAL search_path TO pbr_private, pg_catalog")
            ddl = SCHEMA.replace("PRAGMA foreign_keys=ON;", "").replace(" BLOB ", " BYTEA ")
            for statement in ddl.split(";"):
                if statement.strip():
                    db.execute(statement)
            for table in ("projects", "revisions"):
                db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS marks TEXT NOT NULL DEFAULT '[]'")
            db.execute("REVOKE ALL ON ALL TABLES IN SCHEMA pbr_private FROM PUBLIC")
            for role in ("anon", "authenticated"):
                if db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                    db.execute(f"REVOKE ALL ON SCHEMA pbr_private FROM {role}")
                    db.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA pbr_private FROM {role}")
            for table in ("users", "sessions", "projects", "revisions", "attempts"):
                # No browser-facing RLS policies; the server database owner
                # operates here and the application enforces ownership.
                db.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
