"""Acceso a la base de datos SQLite (feeds, destinos de Telegram y dedupe de items).

Un "destino" es la combinación de un supergrupo (`chat_id`) y, opcionalmente, un
hilo/topic (`thread_id`). Si `thread_id` es NULL, el mensaje va al tema General.
"""
import os
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS feeds (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    url             TEXT NOT NULL UNIQUE,
    name            TEXT,
    enabled         INTEGER NOT NULL DEFAULT 1,
    etag            TEXT,
    modified        TEXT,
    last_checked_at INTEGER,
    error           TEXT,
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS destinations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    TEXT NOT NULL,
    thread_id  INTEGER,
    enabled    INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS seen_items (
    feed_id       INTEGER NOT NULL,
    item_key      TEXT NOT NULL,
    first_seen_at INTEGER NOT NULL,
    PRIMARY KEY (feed_id, item_key)
);
"""


def now_ts() -> int:
    return int(time.time())


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _dicts(conn, sql, params=()):
    cur = conn.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _migrate_legacy_chat_ids(conn):
    """Migra la tabla antigua 'chat_ids' (versión sin hilos) a 'destinations'."""
    exists = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='chat_ids'"
    ).fetchone()
    if not exists:
        return
    count = conn.execute("SELECT COUNT(*) AS c FROM destinations").fetchone()["c"]
    if count == 0:
        conn.execute(
            "INSERT INTO destinations (chat_id, thread_id, enabled, created_at) "
            "SELECT chat_id, NULL, enabled, created_at FROM chat_ids"
        )
    conn.execute("DROP TABLE chat_ids")


def init_db():
    directory = os.path.dirname(os.path.abspath(config.DB_PATH))
    os.makedirs(directory, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate_legacy_chat_ids(conn)
    _seed_destinations()


def _seed_destinations():
    """Siembra los destinos desde el entorno solo cuando la tabla está vacía.

    Combina TELEGRAM_CHAT_ID x TELEGRAM_THREAD_IDS. Sin hilos, crea un destino
    por chat apuntando al tema General (thread_id NULL).
    """
    chats = config.TELEGRAM_CHAT_IDS
    if not chats:
        return
    threads = config.TELEGRAM_THREAD_IDS or [None]
    with connect() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM destinations").fetchone()["c"]
        if count != 0:
            return
        for chat_id in chats:
            for thread_id in threads:
                _insert_destination(conn, chat_id, thread_id)


# ---------------------------------------------------------------- Feeds
def add_feed(url, name=None):
    url = (url or "").strip()
    if not url:
        raise ValueError("La URL no puede estar vacía")
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO feeds (url, name, enabled, created_at) VALUES (?, ?, 1, ?)",
            (url, (name or "").strip() or None, now_ts()),
        )
        return cur.lastrowid


def list_feeds(enabled_only=False):
    with connect() as conn:
        sql = "SELECT * FROM feeds"
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY id"
        return _dicts(conn, sql)


def get_feed(feed_id):
    with connect() as conn:
        rows = _dicts(conn, "SELECT * FROM feeds WHERE id = ?", (feed_id,))
        return rows[0] if rows else None


def update_feed(feed_id, url, name=None):
    with connect() as conn:
        conn.execute(
            "UPDATE feeds SET url = ?, name = ? WHERE id = ?",
            (url.strip(), (name or "").strip() or None, feed_id),
        )


def set_feed_enabled(feed_id, enabled):
    with connect() as conn:
        conn.execute("UPDATE feeds SET enabled = ? WHERE id = ?", (1 if enabled else 0, feed_id))


def delete_feed(feed_id):
    with connect() as conn:
        conn.execute("DELETE FROM seen_items WHERE feed_id = ?", (feed_id,))
        conn.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))


def update_feed_state(feed_id, etag=None, modified=None, error=None):
    with connect() as conn:
        conn.execute(
            "UPDATE feeds SET last_checked_at = ?, error = ?, "
            "etag = COALESCE(?, etag), modified = COALESCE(?, modified) WHERE id = ?",
            (now_ts(), error, etag, modified, feed_id),
        )


# ------------------------------------------------------------ Dedupe
def is_seen(feed_id, item_key):
    with connect() as conn:
        cur = conn.execute(
            "SELECT 1 FROM seen_items WHERE feed_id = ? AND item_key = ?", (feed_id, item_key)
        )
        return cur.fetchone() is not None


def mark_seen(feed_id, item_key):
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO seen_items (feed_id, item_key, first_seen_at) VALUES (?, ?, ?)",
            (feed_id, item_key, now_ts()),
        )


def prune_seen(feed_id, max_age_days=30, max_items=1000):
    cutoff = now_ts() - max_age_days * 86400
    with connect() as conn:
        conn.execute(
            "DELETE FROM seen_items WHERE feed_id = ? AND first_seen_at < ?", (feed_id, cutoff)
        )
        conn.execute(
            "DELETE FROM seen_items WHERE feed_id = ? AND item_key IN ("
            "  SELECT item_key FROM seen_items WHERE feed_id = ? "
            "  ORDER BY first_seen_at DESC LIMIT -1 OFFSET ?)",
            (feed_id, feed_id, max_items),
        )


# --------------------------------------------------------- Destinos
def _parse_thread(value):
    """Convierte un valor de hilo a int o None (tema General)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        raise ValueError("El hilo debe ser un número entero")


def _insert_destination(conn, chat_id, thread_id):
    exists = conn.execute(
        "SELECT 1 FROM destinations WHERE chat_id = ? AND thread_id IS ?",
        (chat_id, thread_id),
    ).fetchone()
    if exists:
        return
    conn.execute(
        "INSERT INTO destinations (chat_id, thread_id, enabled, created_at) VALUES (?, ?, 1, ?)",
        (chat_id, thread_id, now_ts()),
    )


def add_destination(chat_id, thread_id=None):
    chat_id = (chat_id or "").strip()
    if not chat_id:
        raise ValueError("El Chat ID no puede estar vacío")
    thread_id = _parse_thread(thread_id)
    with connect() as conn:
        _insert_destination(conn, chat_id, thread_id)


def list_destinations(enabled_only=False):
    with connect() as conn:
        sql = "SELECT * FROM destinations"
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY id"
        return _dicts(conn, sql)


def get_destination(did_id):
    with connect() as conn:
        rows = _dicts(conn, "SELECT * FROM destinations WHERE id = ?", (did_id,))
        return rows[0] if rows else None


def set_destination_enabled(did_id, enabled):
    with connect() as conn:
        conn.execute(
            "UPDATE destinations SET enabled = ? WHERE id = ?", (1 if enabled else 0, did_id)
        )


def delete_destination(did_id):
    with connect() as conn:
        conn.execute("DELETE FROM destinations WHERE id = ?", (did_id,))
