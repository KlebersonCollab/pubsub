from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def utcnow() -> datetime:
    return datetime.now(UTC)


def utcnow_iso() -> str:
    return utcnow().isoformat()


def translate_sql_for_postgres(sql: str) -> str:
    """Convert SQLite '?' placeholders to PostgreSQL '%s' outside string literals."""
    out: list[str] = []
    in_single = False
    for ch in sql:
        if ch == "'":
            in_single = not in_single
            out.append(ch)
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
    return "".join(out)


class DBSession:
    """Unified DB connection wrapper supporting SQLite and PostgreSQL (psycopg v3)."""

    def __init__(self, raw_conn: Any, dialect: str) -> None:
        self._conn = raw_conn
        self.dialect = dialect

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
        if self.dialect == "postgres":
            pg_sql = translate_sql_for_postgres(sql)
            return self._conn.execute(pg_sql, params)
        return self._conn.execute(sql, params)

    def executescript(self, script: str) -> None:
        if self.dialect == "postgres":
            for stmt in script.split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    self._conn.execute(cleaned)
        else:
            self._conn.executescript(script)


class Database:
    """Thread-safe dual-backend repository supporting SQLite and PostgreSQL via DATABASE_URL."""

    def __init__(self, db_path: str | None = None) -> None:
        raw_url = db_path or os.getenv("DATABASE_URL") or "pubsub.db"
        if raw_url.startswith(("postgresql://", "postgres://")):
            self.dialect = "postgres"
            self.dsn = raw_url
            self.db_path = raw_url
        else:
            self.dialect = "sqlite"
            if raw_url.startswith("sqlite:///"):
                cleaned = raw_url.removeprefix("sqlite:///")
            elif raw_url.startswith("sqlite://"):
                cleaned = raw_url.removeprefix("sqlite://")
            else:
                cleaned = raw_url
            self.db_path = cleaned
            self.dsn = cleaned
            if cleaned != ":memory:":
                Path(cleaned).parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> DBSession:
        if self.dialect == "postgres":
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:
                raise RuntimeError(
                    "PostgreSQL DATABASE_URL requires psycopg. Install with: uv sync --extra postgres"
                ) from exc
            conn = psycopg.connect(self.dsn, row_factory=dict_row)
            return DBSession(conn, "postgres")

        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return DBSession(conn, "sqlite")

    @contextmanager
    def transaction(self) -> Iterator[DBSession]:
        with self._lock:
            session = self._connect()
            try:
                yield session
                session._conn.commit()
            except Exception:
                session._conn.rollback()
                raise
            finally:
                session._conn.close()

    def _init_schema(self) -> None:
        id_col = (
            "SERIAL PRIMARY KEY"
            if self.dialect == "postgres"
            else "INTEGER PRIMARY KEY AUTOINCREMENT"
        )
        with self.transaction() as conn:
            conn.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS topics (
                    name TEXT PRIMARY KEY,
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS subscriptions (
                    name TEXT PRIMARY KEY,
                    topic_name TEXT NOT NULL REFERENCES topics(name) ON DELETE CASCADE,
                    delivery_type TEXT NOT NULL CHECK(delivery_type IN ('pull', 'push')),
                    push_endpoint TEXT,
                    ack_deadline_seconds INTEGER NOT NULL DEFAULT 10,
                    max_delivery_attempts INTEGER NOT NULL DEFAULT 5,
                    dead_letter_topic TEXT REFERENCES topics(name) ON DELETE SET NULL,
                    filter_attributes_json TEXT NOT NULL DEFAULT '{{}}',
                    retry_backoff_seconds INTEGER NOT NULL DEFAULT 0,
                    signing_secret TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    message_id TEXT PRIMARY KEY,
                    topic_name TEXT NOT NULL REFERENCES topics(name) ON DELETE CASCADE,
                    payload_json TEXT NOT NULL,
                    payload_type TEXT NOT NULL DEFAULT 'json',
                    attributes_json TEXT NOT NULL DEFAULT '{{}}',
                    ordering_key TEXT,
                    published_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS deliveries (
                    delivery_id {id_col},
                    subscription_name TEXT NOT NULL REFERENCES subscriptions(name) ON DELETE CASCADE,
                    message_id TEXT NOT NULL REFERENCES messages(message_id) ON DELETE CASCADE,
                    ordering_key TEXT,
                    status TEXT NOT NULL CHECK(status IN ('pending', 'in_flight', 'acked', 'dead_lettered', 'failed')),
                    ack_id TEXT,
                    delivery_attempts INTEGER NOT NULL DEFAULT 0,
                    ack_deadline_at TEXT,
                    next_retry_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_deliveries_sub_status
                    ON deliveries(subscription_name, status, delivery_id);

                CREATE INDEX IF NOT EXISTS idx_deliveries_ack_id
                    ON deliveries(ack_id);

                CREATE TABLE IF NOT EXISTS demo_subscriber_configs (
                    subscriber_name TEXT PRIMARY KEY,
                    fail_mode INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS demo_subscriber_logs (
                    id {id_col},
                    subscriber_name TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    subscription_name TEXT NOT NULL,
                    duplicate_ignored INTEGER NOT NULL DEFAULT 0,
                    status_code INTEGER NOT NULL DEFAULT 200,
                    signature_valid INTEGER,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE UNIQUE INDEX IF NOT EXISTS idx_demo_idempotency
                    ON demo_subscriber_logs(subscriber_name, message_id)
                    WHERE duplicate_ignored = 0 AND status_code < 400;

                CREATE TABLE IF NOT EXISTS audit_events (
                    id {id_col},
                    event_type TEXT NOT NULL,
                    topic_name TEXT NOT NULL,
                    subscription_name TEXT,
                    message_id TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_clients (
                    client_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    secret_hash TEXT NOT NULL,
                    scopes_json TEXT NOT NULL DEFAULT '["admin"]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    scopes_json TEXT NOT NULL DEFAULT '["admin"]',
                    created_at TEXT NOT NULL
                );
                """
            )
            if self.dialect == "sqlite":
                self._migrate_sqlite(conn)

    def _migrate_sqlite(self, conn: DBSession) -> None:
        """Safely add new columns to pre-existing SQLite databases."""
        migrations = [
            ("subscriptions", "filter_attributes_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("subscriptions", "retry_backoff_seconds", "INTEGER NOT NULL DEFAULT 0"),
            ("subscriptions", "signing_secret", "TEXT"),
            ("deliveries", "next_retry_at", "TEXT"),
            ("demo_subscriber_logs", "signature_valid", "INTEGER"),
            ("api_clients", "scopes_json", "TEXT NOT NULL DEFAULT '[\"admin\"]'"),
        ]
        for table, col, definition in migrations:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if col not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")


def serialize_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def deserialize_json(raw: str) -> Any:
    return json.loads(raw)
