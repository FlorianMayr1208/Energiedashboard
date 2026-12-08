"""SQLite-Verbindung und Schema-Migrationen (über PRAGMA user_version)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

from flask import Flask, current_app, g

SCHEMA_DIR = Path(__file__).resolve().parent
# Position + 1 = Schema-Version. Neue Migrationen nur anhängen, nie ändern.
MIGRATIONEN = ["schema.sql"]


def verbinden(pfad: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(pfad, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _anweisungen(sql: str) -> Iterator[str]:
    puffer = ""
    for zeile in sql.splitlines(keepends=True):
        puffer += zeile
        if sqlite3.complete_statement(puffer):
            if puffer.strip():
                yield puffer.strip()
            puffer = ""


def migrieren(conn: sqlite3.Connection) -> int:
    """Bringt das Schema auf den neuesten Stand. Sicher bei parallelem Start (BEGIN IMMEDIATE)."""
    ziel = len(MIGRATIONEN)
    alt = conn.isolation_level
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for nr in range(version, ziel):
                sql = (SCHEMA_DIR / MIGRATIONEN[nr]).read_text(encoding="utf-8")
                for anweisung in _anweisungen(sql):
                    conn.execute(anweisung)
            if version < ziel:
                conn.execute(f"PRAGMA user_version = {ziel}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.isolation_level = alt
    return ziel


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = verbinden(current_app.config["DATABASE"])
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app: Flask) -> None:
    from . import legacy

    app.teardown_appcontext(close_db)
    with closing(verbinden(app.config["DATABASE"])) as conn:
        migrieren(conn)
        if app.config["STARTDATEN_IMPORT"]:
            ergebnis = legacy.startdaten_importieren(conn, Path(app.config["LEGACY_JSON"]))
            if ergebnis:
                app.logger.info("Startdaten importiert: %s", ergebnis)
