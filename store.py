"""SQLite storage for users and saved reports. Every report query is scoped
by user_id so one account can never read another's reports."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_user ON reports(user_id, created_at);
"""


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


class Store:
    def __init__(self, path):
        self.path = path
        with self._conn() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:  # commits on success, rolls back on error
                yield db
        finally:
            db.close()

    def _one(self, sql, args=()):
        with self._conn() as db:
            return db.execute(sql, args).fetchone()

    # users

    def create_user(self, email, password):
        pw_hash = generate_password_hash(password, method="pbkdf2:sha256:600000")
        try:
            with self._conn() as db:
                cur = db.execute(
                    "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                    (email.lower(), pw_hash, _now()),
                )
                return cur.lastrowid
        except sqlite3.IntegrityError:
            return None

    def authenticate(self, email, password):
        row = self._one("SELECT * FROM users WHERE email = ?", (email.lower(),))
        if row and check_password_hash(row["password_hash"], password):
            return row["id"]
        return None

    def get_user(self, user_id):
        return self._one(
            "SELECT id, email, created_at FROM users WHERE id = ?", (user_id,)
        )

    def user_id_for(self, email):
        row = self._one("SELECT id FROM users WHERE email = ?", (email.lower(),))
        return row["id"] if row else None

    # reports

    def save_report(self, user_id, report):
        with self._conn() as db:
            cur = db.execute(
                "INSERT INTO reports (user_id, question, report_json, created_at) VALUES (?, ?, ?, ?)",
                (user_id, report["question"], json.dumps(report), _now()),
            )
            return cur.lastrowid

    def list_reports(self, user_id, limit=None):
        sql = "SELECT id, question, created_at FROM reports WHERE user_id = ? ORDER BY id DESC"
        args = (user_id,)
        if limit:
            sql += " LIMIT ?"
            args += (limit,)
        with self._conn() as db:
            return db.execute(sql, args).fetchall()

    def get_report(self, user_id, report_id):
        row = self._one(
            "SELECT * FROM reports WHERE id = ? AND user_id = ?", (report_id, user_id)
        )
        if not row:
            return None
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            **json.loads(row["report_json"]),
        }

    def delete_report(self, user_id, report_id):
        with self._conn() as db:
            cur = db.execute(
                "DELETE FROM reports WHERE id = ? AND user_id = ?", (report_id, user_id)
            )
            return cur.rowcount > 0

    def stats(self, user_id):
        """Report count, total sources and per-type source counts for the dashboard."""
        with self._conn() as db:
            rows = db.execute(
                "SELECT report_json FROM reports WHERE user_id = ?", (user_id,)
            ).fetchall()
        mix = {}
        for r in rows:
            for s in json.loads(r["report_json"]).get("sources", []):
                mix[s["type"]] = mix.get(s["type"], 0) + 1
        return {"reports": len(rows), "sources": sum(mix.values()), "mix": mix}
