"""Small usage limits for the public demo.

Per-session caps live in Streamlit session state. The daily cap is a tiny
SQLite counter, so extra tabs and reruns share it. Both are best-effort: a
counter that cannot be written must never break the app, so failures fail open
and the Azure TPM limit remains the backstop.
"""

import sqlite3
from datetime import date

from . import config

USAGE_DB = config.ROOT / "data" / "usage.sqlite"


def _day():
    return date.today().isoformat()


def _connect(path=None):
    conn = sqlite3.connect(str(path or USAGE_DB), timeout=5)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS usage ("
        "day TEXT PRIMARY KEY, count INTEGER NOT NULL)"
    )
    return conn


def today_count(path=None):
    """Questions asked today, or 0 if the counter is unavailable."""
    conn = None
    try:
        conn = _connect(path)
        row = conn.execute(
            "SELECT count FROM usage WHERE day = ?", (_day(),)
        ).fetchone()
        return int(row[0]) if row else 0
    except sqlite3.Error:
        return 0
    finally:
        if conn is not None:
            conn.close()


def take(limit=200, path=None):
    """Reserve one question for today. Returns (allowed, used_after).

    A ``limit`` of 0 or less disables the daily cap. If the counter cannot be
    written, the question is allowed: the model rate limit still applies.
    """
    if limit <= 0:
        return True, 0
    conn = None
    try:
        conn = _connect(path)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT count FROM usage WHERE day = ?", (_day(),)
        ).fetchone()
        used = int(row[0]) if row else 0
        if used >= limit:
            conn.rollback()
            return False, used
        conn.execute(
            "INSERT INTO usage (day, count) VALUES (?, 1) "
            "ON CONFLICT(day) DO UPDATE SET count = count + 1",
            (_day(),),
        )
        conn.commit()
        return True, used + 1
    except sqlite3.Error:
        return True, 0
    finally:
        if conn is not None:
            conn.close()
