import json
import os
import sqlite3
import hashlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))
LIST_FIELDS = ("courses", "years", "categories", "states", "manual_checks",
               "extra_sources", "verification_notes")
# Demo records that official schemes replaced. Removed from older databases.
RETIRED = ("merit-excellence", "women-stem", "ews-access")
NEW_COLUMNS = {
    "source_url": "TEXT",
    "extra_sources": "TEXT NOT NULL DEFAULT '[]'",
    "deadline_source_url": "TEXT",
    "last_verified": "TEXT",
    "verification_notes": "TEXT NOT NULL DEFAULT '[]'",
    "demo_config_hash": "TEXT",
}


def db_path():
    return os.environ.get("SCHOLARTRACK_DB", str(ROOT / "scholartrack.db"))


def today():
    """Deadlines are judged by the Indian calendar date."""
    return datetime.now(IST).date()


@contextmanager
def connect():
    """One transaction per block: commit on success, roll back on error."""
    conn = sqlite3.connect(db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with connect() as conn:
        conn.executescript((ROOT / "app" / "schema.sql").read_text(encoding="utf-8"))
        have = {row["name"] for row in conn.execute("PRAGMA table_info(scholarships)")}
        for name, kind in NEW_COLUMNS.items():
            if name not in have:
                conn.execute(f"ALTER TABLE scholarships ADD COLUMN {name} {kind}")
        sync(conn)



def sync(conn):
    """Load scholarship data while preserving student accounts and progress."""
    conn.executemany(
        "DELETE FROM scholarships WHERE slug = ?",
        [(slug,) for slug in RETIRED]
    )

    records = json.loads(
        (ROOT / "data" / "scholarships.json").read_text(encoding="utf-8")
    )

    for original in records:
        record = dict(original)
        config_hash = hashlib.sha256(
            json.dumps(
                original, sort_keys=True, ensure_ascii=False
            ).encode("utf-8")
        ).hexdigest()

        documents = record.pop("documents")
        row = conn.execute(
            "SELECT id, demo_config_hash FROM scholarships WHERE slug = ?",
            (record["slug"],)
        ).fetchone()

        if row and record["is_demo"]:
            if row["demo_config_hash"] is None:
                conn.execute(
                    "UPDATE scholarships SET demo_config_hash = ? WHERE id = ?",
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
                record.get(field, []), ensure_ascii=False
            )

        if row:
            scholarship_id = row["id"]
            changes = ", ".join(
                f"{name} = :{name}" for name in record
            )
            conn.execute(
                f"UPDATE scholarships SET {changes} WHERE id = :id",
                {**record, "id": scholarship_id}
            )
        else:
            columns = ", ".join(record)
            marks = ", ".join(f":{name}" for name in record)
            scholarship_id = conn.execute(
                f"INSERT INTO scholarships ({columns}) VALUES ({marks})",
                record
            ).lastrowid

        conn.executemany(
            "INSERT OR IGNORE INTO scholarship_documents "
            "(scholarship_id, name) VALUES (?, ?)",
            [(scholarship_id, name) for name in documents]
        )

        conn.execute(
            "DELETE FROM scholarship_documents "
            f"WHERE scholarship_id = ? AND name NOT IN "
            f"({', '.join('?' * len(documents))})",
            (scholarship_id, *documents)
        )
    """Load data/scholarships.json without touching accounts.

    Official records are refreshed on every start. Demo records are only added,
    so their relative deadlines do not reset.
    """
    conn.executemany("DELETE FROM scholarships WHERE slug = ?", [(slug,) for slug in RETIRED])
    records = json.loads((ROOT / "data" / "scholarships.json").read_text(encoding="utf-8"))
    for record in records:
        record = dict(record)
        documents = record.pop("documents")
        row = conn.execute("SELECT id FROM scholarships WHERE slug = ?", (record["slug"],)).fetchone()
        if row and record["is_demo"]:
            continue
        # Demo records give "days from today" so the demo never goes stale.
        for kind in ("application", "verification"):
            days = record.pop(f"{kind}_in_days", None)
            if days is not None:
                record[f"{kind}_deadline"] = (today() + timedelta(days=days)).isoformat()
        for field in LIST_FIELDS:
            record[field] = json.dumps(record.get(field, []), ensure_ascii=False)
        if row:
            scholarship_id = row["id"]
            changes = ", ".join(f"{name} = :{name}" for name in record)
            conn.execute(f"UPDATE scholarships SET {changes} WHERE id = :id", {**record, "id": scholarship_id})
        else:
            columns = ", ".join(record)
            marks = ", ".join(f":{name}" for name in record)
            scholarship_id = conn.execute(
                f"INSERT INTO scholarships ({columns}) VALUES ({marks})", record).lastrowid
        # Keep existing document rows, so ticked progress survives.
        conn.executemany(
            "INSERT OR IGNORE INTO scholarship_documents (scholarship_id, name) VALUES (?, ?)",
            [(scholarship_id, name) for name in documents])
        conn.execute(
            f"DELETE FROM scholarship_documents WHERE scholarship_id = ? "
            f"AND name NOT IN ({', '.join('?' * len(documents))})", (scholarship_id, *documents))
