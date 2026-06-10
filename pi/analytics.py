"""Exhibition analytics — SQLite-backed usage tracking.

Records sessions (handset up/down), plays (file + duration), and raw
events to analytics.db alongside config.json. All writes are non-blocking
and safe to call from any thread.

Schema:
  sessions — one row per handset lift/put-down
  plays    — one row per file playback within a session
  events   — raw timestamped event log for anything else
"""
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone

import hwconfig

DB_PATH = os.path.join(hwconfig.BASE_DIR, "analytics.db")

_lock               = threading.Lock()
_current_session_id = None
_current_play_id    = None
_play_start_t       = None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    return conn


def setup():
    with _db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                start_time  TEXT NOT NULL,
                end_time    TEXT,
                duration_s  REAL,
                play_count  INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS plays (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id      INTEGER,
                filename        TEXT NOT NULL,
                button_index    INTEGER,
                start_time      TEXT NOT NULL,
                duration_s      REAL,
                file_duration_s REAL,
                completed       INTEGER DEFAULT 0,
                master_volume   REAL,
                button_volume   REAL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            );
            CREATE TABLE IF NOT EXISTS events (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT NOT NULL,
                event_type  TEXT NOT NULL,
                data        TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_plays_filename ON plays(filename);
            CREATE INDEX IF NOT EXISTS idx_plays_session  ON plays(session_id);
            CREATE INDEX IF NOT EXISTS idx_events_time    ON events(timestamp);
        """)
    import logbus
    logbus.log("Analytics ready — %s" % DB_PATH)


# ── Write side (called from GPIO / player threads) ───────────────────────────

def on_session_start():
    global _current_session_id
    try:
        with _lock:
            t = _now()
            with _db() as conn:
                cur = conn.execute("INSERT INTO sessions (start_time) VALUES (?)", (t,))
                _current_session_id = cur.lastrowid
            _write_event("handset_up", {"session_id": _current_session_id})
    except Exception:
        pass


def on_session_end():
    global _current_session_id
    try:
        with _lock:
            if _current_session_id is None:
                return
            sid = _current_session_id
            t   = _now()
            with _db() as conn:
                row = conn.execute(
                    "SELECT start_time FROM sessions WHERE id=?", (sid,)
                ).fetchone()
                dur = None
                if row:
                    try:
                        dur = (datetime.fromisoformat(t) -
                               datetime.fromisoformat(row[0])).total_seconds()
                    except Exception:
                        pass
                conn.execute(
                    "UPDATE sessions SET end_time=?, duration_s=? WHERE id=?",
                    (t, dur, sid)
                )
            _write_event("handset_down", {"session_id": sid, "duration_s": dur})
            _current_session_id = None
    except Exception:
        pass


def on_play_start(filename, button_index, master_volume, button_volume, file_duration_s):
    global _current_play_id, _play_start_t
    try:
        with _lock:
            t = _now()
            _play_start_t = time.monotonic()
            with _db() as conn:
                cur = conn.execute(
                    """INSERT INTO plays
                       (session_id, filename, button_index, start_time,
                        file_duration_s, master_volume, button_volume)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (_current_session_id, filename, button_index, t,
                     file_duration_s, master_volume, button_volume)
                )
                _current_play_id = cur.lastrowid
                if _current_session_id is not None:
                    conn.execute(
                        "UPDATE sessions SET play_count = play_count + 1 WHERE id=?",
                        (_current_session_id,)
                    )
            _write_event("play_start", {
                "play_id": _current_play_id,
                "filename": filename,
                "button_index": button_index,
            })
    except Exception:
        pass


def on_play_end():
    global _current_play_id, _play_start_t
    try:
        with _lock:
            if _current_play_id is None:
                return
            pid = _current_play_id
            dur = (time.monotonic() - _play_start_t) if _play_start_t else None
            with _db() as conn:
                row = conn.execute(
                    "SELECT file_duration_s FROM plays WHERE id=?", (pid,)
                ).fetchone()
                file_dur  = row[0] if row else None
                completed = 0
                if dur is not None and file_dur and file_dur > 0:
                    completed = 1 if dur >= file_dur * 0.9 else 0
                conn.execute(
                    "UPDATE plays SET duration_s=?, completed=? WHERE id=?",
                    (dur, completed, pid)
                )
            _write_event("play_end", {"play_id": pid, "duration_s": dur})
            _current_play_id = None
            _play_start_t    = None
    except Exception:
        pass


def on_button_event(button_index, pressed, handset_up):
    try:
        _write_event(
            "button_press" if pressed else "button_release",
            {"button_index": button_index, "handset_up": handset_up}
        )
    except Exception:
        pass


def _write_event(event_type, data=None):
    try:
        with _db() as conn:
            conn.execute(
                "INSERT INTO events (timestamp, event_type, data) VALUES (?, ?, ?)",
                (_now(), event_type, json.dumps(data) if data else None)
            )
    except Exception:
        pass


# ── Read side (called from Flask request threads) ────────────────────────────

def summary():
    with _db() as conn:
        total_sessions = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE end_time IS NOT NULL"
        ).fetchone()[0]
        total_plays = conn.execute(
            "SELECT COUNT(*) FROM plays WHERE duration_s IS NOT NULL"
        ).fetchone()[0]
        avg_session = conn.execute(
            "SELECT AVG(duration_s) FROM sessions WHERE duration_s IS NOT NULL"
        ).fetchone()[0]
        total_listen = conn.execute(
            "SELECT SUM(duration_s) FROM plays WHERE duration_s IS NOT NULL"
        ).fetchone()[0]
        most_played = conn.execute(
            "SELECT filename, COUNT(*) AS cnt FROM plays GROUP BY filename "
            "ORDER BY cnt DESC LIMIT 1"
        ).fetchone()
        date_range = conn.execute(
            "SELECT MIN(start_time), MAX(start_time) FROM sessions"
        ).fetchone()
    return {
        "total_sessions":    total_sessions or 0,
        "total_plays":       total_plays or 0,
        "avg_session_s":     round(avg_session, 1) if avg_session else 0,
        "total_listen_s":    round(total_listen, 1) if total_listen else 0,
        "most_played_file":  most_played[0] if most_played else None,
        "most_played_count": most_played[1] if most_played else 0,
        "date_first":        (date_range[0] or "")[:10],
        "date_last":         (date_range[1] or "")[:10],
    }


def plays_by_file():
    with _db() as conn:
        rows = conn.execute("""
            SELECT
                filename,
                button_index,
                COUNT(*)                    AS play_count,
                AVG(duration_s)             AS avg_duration_s,
                SUM(duration_s)             AS total_duration_s,
                AVG(CASE WHEN file_duration_s > 0
                    THEN CAST(duration_s AS REAL) / file_duration_s
                    ELSE NULL END)          AS avg_completion,
                AVG(master_volume)          AS avg_master_vol,
                AVG(button_volume)          AS avg_button_vol
            FROM plays
            WHERE duration_s IS NOT NULL
            GROUP BY filename
            ORDER BY play_count DESC
        """).fetchall()
    return [dict(r) for r in rows]


def timeline():
    with _db() as conn:
        by_hour = conn.execute("""
            SELECT CAST(strftime('%H', start_time) AS INTEGER) AS hour,
                   COUNT(*) AS count
            FROM plays GROUP BY hour ORDER BY hour
        """).fetchall()
        by_day = conn.execute("""
            SELECT substr(start_time, 1, 10) AS date, COUNT(*) AS count
            FROM plays GROUP BY date ORDER BY date
        """).fetchall()
    return {
        "by_hour": [dict(r) for r in by_hour],
        "by_day":  [dict(r) for r in by_day],
    }


def sessions_list(limit=200):
    with _db() as conn:
        sessions = conn.execute("""
            SELECT id, start_time, end_time, duration_s, play_count
            FROM sessions ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()
        result = []
        for s in sessions:
            plays = conn.execute("""
                SELECT filename, button_index, start_time, duration_s,
                       file_duration_s, completed, master_volume, button_volume
                FROM plays WHERE session_id=? ORDER BY id
            """, (s["id"],)).fetchall()
            result.append({**dict(s), "plays": [dict(p) for p in plays]})
    return result


def csv_export():
    with _db() as conn:
        rows = conn.execute("""
            SELECT p.id, p.session_id, p.filename, p.button_index,
                   p.start_time, p.duration_s, p.file_duration_s,
                   p.completed, p.master_volume, p.button_volume,
                   s.start_time AS session_start, s.duration_s AS session_duration_s
            FROM plays p
            LEFT JOIN sessions s ON p.session_id = s.id
            ORDER BY p.id
        """).fetchall()
    return [dict(r) for r in rows]
