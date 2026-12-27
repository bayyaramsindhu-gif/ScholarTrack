
import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


ROOT = Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))

LIST_FIELDS = (
    "courses",
    "years",
    "categories",
    "states",
    "manual_checks",
    "extra_sources",
    "verification_notes",
)

RETIRED = ("merit-excellence", "women-stem", "ews-access")

NEW_COLUMNS = {
    "source_url": "TEXT",
    "extra_sources": "TEXT NOT NULL DEFAULT '[]'",
    "deadline_source_url": "TEXT",
    "last_verified": "TEXT",
    "verification_notes": "TEXT NOT NULL DEFAULT '[]'",
    "demo_config_hash": "TEXT",
}


def is_postgres():
    return bool(os.environ.get("DATABASE_URL"))
def execute(conn, sql, params=()):
    """Execute SQL using the configured database's parameter syntax."""

    if not is_postgres():
        return conn.execute(sql, params)

    if sql.lstrip().upper().startswith("INSERT OR IGNORE INTO"):
        sql = re.sub(
            r"^\s*INSERT\s+OR\s+IGNORE\s+INTO",
            "INSERT INTO",
            sql,
            count=1,
            flags=re.IGNORECASE
        )
        sql = sql.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"

    sql = re.sub(r":([A-Za-z_]\w*)", r"%(\1)s", sql)
    sql = sql.replace("?", "%s")

    return conn.execute(sql, params)

def db_path():
    return os.environ.get(
        "SCHOLARTRACK_DB",
        str(ROOT / "scholartrack.db")
    )


def today():
    """Deadlines are judged by the Indian calendar date."""
    return datetime.now(IST).date()


@contextmanager
def connect():
    """Open a transaction using the configured database."""
    if is_postgres():
        conn = psycopg.connect(
            os.environ["DATABASE_URL"],
            row_factory=dict_row
        )
    else:
        conn = sqlite3.connect(db_path(), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")

    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    if is_postgres():
        schema_path = ROOT / "app" / "schema_postgres.sql"

        if not schema_path.exists():
            raise RuntimeError(
                "PostgreSQL schema is missing: app/schema_postgres.sql"
            )

        with connect() as conn:
            schema_sql = schema_path.read_text(encoding="utf-8")

            for statement in schema_sql.split(";"):
                if statement.strip():
                    conn.execute(statement)

            sync(conn)

        return

    with connect() as conn:
        conn.executescript(
            (ROOT / "app" / "schema.sql").read_text(encoding="utf-8")
        )

        have = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(scholarships)"
            )
        }

        for name, kind in NEW_COLUMNS.items():
            if name not in have:
                conn.execute(
                    f"ALTER TABLE scholarships ADD COLUMN {name} {kind}"
                )

        sync(conn)


def sync(conn):
    """Load scholarship data while preserving student progress."""

    if is_postgres():
        with conn.cursor() as cur:
            cur.executemany(
                "DELETE FROM scholarships WHERE slug = %s",
                [(slug,) for slug in RETIRED]
            )
    else:
        conn.executemany(
            "DELETE FROM scholarships WHERE slug = ?",
            [(slug,) for slug in RETIRED]
        )

    records = json.loads(
        (ROOT / "data" / "scholarships.json").read_text(
            encoding="utf-8"
        )
    )

    for original in records:
        record = dict(original)

        config_hash = hashlib.sha256(
            json.dumps(
                original,
                sort_keys=True,
                ensure_ascii=False
            ).encode("utf-8")
        ).hexdigest()

        documents = record.pop("documents")
        if is_postgres():
            record["is_demo"] = int(record["is_demo"])
        if is_postgres():
            row = conn.execute(
                "SELECT id, demo_config_hash FROM scholarships "
                "WHERE slug = %s",
                (record["slug"],)
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id, demo_config_hash FROM scholarships "
                "WHERE slug = ?",
                (record["slug"],)
            ).fetchone()

        if row and record["is_demo"]:
            if row["demo_config_hash"] is None:
                if is_postgres():
                    conn.execute(
                        "UPDATE scholarships SET demo_config_hash = %s "
                        "WHERE id = %s",
                        (config_hash, row["id"])
                    )
                else:
                    conn.execute(
                        "UPDATE scholarships SET demo_config_hash = ? "
                        "WHERE id = ?",
                        (config_hash, row["id"])
                    )

                continue

            if row["demo_config_hash"] == config_hash:
                continue

        if record["is_demo"]:
            record["demo_config_hash"] = config_hash

        for kind in ("application", "verification"):
            days = record.pop(f"{kind}_in_days", None)

            if days is not None:
                record[f"{kind}_deadline"] = (
                    today() + timedelta(days=days)
                ).isoformat()

        for field in LIST_FIELDS:
            record[field] = json.dumps(
                record.get(field, []),
                ensure_ascii=False
            )

        if row:
            scholarship_id = row["id"]

            changes = ", ".join(
                f"{name} = %({name})s" if is_postgres()
                else f"{name} = :{name}"
                for name in record
            )

            if is_postgres():
                conn.execute(
                    f"UPDATE scholarships SET {changes} "
                    "WHERE id = %(id)s",
                    {**record, "id": scholarship_id}
                )
            else:
                conn.execute(
                    f"UPDATE scholarships SET {changes} WHERE id = :id",
                    {**record, "id": scholarship_id}
                )

        else:
            columns = ", ".join(record)

            if is_postgres():
                marks = ", ".join(
                    f"%({name})s" for name in record
                )

                scholarship_id = conn.execute(
                    f"INSERT INTO scholarships ({columns}) "
                    f"VALUES ({marks}) RETURNING id",
                    record
                ).fetchone()["id"]

            else:
                marks = ", ".join(
                    f":{name}" for name in record
                )

                scholarship_id = conn.execute(
                    f"INSERT INTO scholarships ({columns}) "
                    f"VALUES ({marks})",
                    record
                ).lastrowid

        if is_postgres():
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO scholarship_documents "
                    "(scholarship_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (scholarship_id, name) DO NOTHING",
                    [
                        (scholarship_id, name)
                        for name in documents
                    ]
                )

            conn.execute(
                "DELETE FROM scholarship_documents "
                "WHERE scholarship_id = %s "
                "AND name <> ALL(%s)",
                (scholarship_id, documents)
            )

        else:
            conn.executemany(
                "INSERT OR IGNORE INTO scholarship_documents "
                "(scholarship_id, name) VALUES (?, ?)",
                [
                    (scholarship_id, name)
                    for name in documents
                ]
            )

            if documents:
                conn.execute(
                    "DELETE FROM scholarship_documents "
                    "WHERE scholarship_id = ? "
                    f"AND name NOT IN "
                    f"({', '.join('?' * len(documents))})",
                    (scholarship_id, *documents)
                )
            else:
                conn.execute(
                    "DELETE FROM scholarship_documents "
                    "WHERE scholarship_id = ?",
                    (scholarship_id,)
                )
