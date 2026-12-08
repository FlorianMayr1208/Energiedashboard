from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pytest

from energie import repo, wetter
from energie.backup import backup_erstellen, backup_status
from energie.db import migrieren, verbinden


@pytest.fixture
def conn(tmp_path):
    with closing(verbinden(tmp_path / "w.db")) as c:
        migrieren(c)
        yield c


def _antwort(von: date, bis: date, temp: float, null_ab: date | None = None) -> dict:
    tage = [von + timedelta(days=i) for i in range((bis - von).days + 1)]
    return {
        "daily": {
            "time": [d.isoformat() for d in tage],
            "temperature_2m_mean": [None if null_ab and d >= null_ab else temp for d in tage],
        }
    }


def test_aktualisieren_ohne_standort(conn):
    with pytest.raises(wetter.WetterFehler):
        wetter.aktualisieren(conn, date(2026, 12, 8))


def test_aktualisieren_archiv_und_aktuelle_tage(conn, monkeypatch):
    heute = date(2026, 12, 8)
    with conn:
        repo.einstellung_setzen(conn, "ort_lat", "48.21")
        repo.einstellung_setzen(conn, "ort_lon", "16.37")
    aufrufe = []

    def fake(url, params, timeout=30):
        aufrufe.append((url, params))
        if url == wetter.ARCHIV_URL:
            von, bis = (
                date.fromisoformat(params["start_date"]),
                date.fromisoformat(params["end_date"]),
            )
            return _antwort(von, bis, 5.0, null_ab=date(2026, 12, 3))  # Archiv hinkt nach
        return _antwort(heute - timedelta(days=14), heute, 1.0)

    monkeypatch.setattr(wetter, "_get_json", fake)
    wetter.aktualisieren(conn, heute, jahre=2)
    temps = repo.temperaturen(conn)
    assert min(temps) == date(2024, 1, 1) and max(temps) == date(2026, 12, 7)
    assert temps[date(2026, 12, 2)] == 5.0  # Archiv
    assert temps[date(2026, 12, 5)] == 1.0  # vorläufig
    assert date(2026, 12, 8) not in temps  # heute ist noch nicht vorbei

    # Zweiter Lauf: nur Nachlauf abfragen, Archiv überschreibt vorläufige Werte
    def fake2(url, params, timeout=30):
        if url == wetter.ARCHIV_URL:
            assert params["start_date"] == (date(2026, 12, 2) - timedelta(days=10)).isoformat()
            von, bis = (
                date.fromisoformat(params["start_date"]),
                date.fromisoformat(params["end_date"]),
            )
            return _antwort(von, bis, 7.0)
        return _antwort(heute - timedelta(days=14), heute, 1.0)

    monkeypatch.setattr(wetter, "_get_json", fake2)
    wetter.aktualisieren(conn, heute + timedelta(days=1), jahre=2)
    temps = repo.temperaturen(conn)
    assert temps[date(2026, 12, 5)] == 7.0
    assert temps[date(2026, 12, 8)] == 7.0


def test_backup_und_aufraeumen(tmp_path):
    db = tmp_path / "energie.db"
    with closing(verbinden(db)) as c:
        migrieren(c)
        with c:
            repo.einstellung_setzen(c, "x", "1")
    ziel = tmp_path / "backups"
    ziel.mkdir()
    for i in range(5):
        (ziel / f"energie-2020-01-0{i + 1}.db").write_bytes(b"alt")
    pfad = backup_erstellen(db, ziel, behalten=3)
    assert sorted(p.name for p in ziel.iterdir())[-1] == pfad.name
    assert len(list(ziel.iterdir())) == 3
    with closing(sqlite3.connect(pfad)) as c:
        assert c.execute("SELECT value FROM einstellung WHERE key = 'x'").fetchone()[0] == "1"
    assert backup_status(ziel)["anzahl"] == 3
    assert backup_status(tmp_path / "fehlt") == {"anzahl": 0, "letztes": None, "datei": None}
