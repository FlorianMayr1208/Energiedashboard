"""Konsistente SQLite-Sicherungen (Online-Backup-API, auch während die App läuft)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .zeit import TZ

MUSTER = "energie-*.db"


def backup_erstellen(db_pfad: Path, ziel_dir: Path, behalten: int = 30) -> Path:
    ziel_dir.mkdir(parents=True, exist_ok=True)
    ziel = ziel_dir / f"energie-{datetime.now(TZ):%Y-%m-%d}.db"
    with closing(sqlite3.connect(db_pfad)) as quelle, closing(sqlite3.connect(ziel)) as kopie:
        quelle.backup(kopie)
    for alt in sorted(ziel_dir.glob(MUSTER))[:-behalten]:
        alt.unlink()
    return ziel


def backup_status(ziel_dir: Path) -> dict:
    dateien = sorted(ziel_dir.glob(MUSTER)) if ziel_dir.exists() else []
    letzte = dateien[-1] if dateien else None
    return {
        "anzahl": len(dateien),
        "letztes": datetime.fromtimestamp(letzte.stat().st_mtime, UTC)
        .astimezone(TZ)
        .isoformat(timespec="seconds")
        if letzte
        else None,
        "datei": letzte.name if letzte else None,
    }
