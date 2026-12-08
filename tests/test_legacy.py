"""Übernahme der Version-1-Daten und Vergleich mit deren (fehlerhafter) Berechnung."""

from __future__ import annotations

import json
import shutil
from itertools import pairwise
from pathlib import Path

import pytest

from energie import create_app, repo
from energie.db import verbinden
from energie.legacy import ablesungen_importieren

FIXTURE = Path(__file__).parent / "fixtures" / "verbrauch_v1.json"


@pytest.fixture
def daten_dir(tmp_path):
    shutil.copy(FIXTURE, tmp_path / "verbrauch.json")
    return tmp_path


def _app(daten_dir):
    return create_app(
        {
            "TESTING": True,
            "DATA_DIR": daten_dir,
            "DATABASE": daten_dir / "energie.db",
            "LEGACY_JSON": daten_dir / "verbrauch.json",
            "BACKUP_DIR": daten_dir / "backups",
        }
    )


def test_startdaten_werden_einmalig_importiert(daten_dir):
    app = _app(daten_dir)
    with verbinden(app.config["DATABASE"]) as conn:
        assert len(repo.abrechnungen(conn)) == 6
        assert len(repo.tarife(conn)) == 1
        ablesungen = repo.ablesungen(conn)
    eintraege = json.loads(FIXTURE.read_text())["eintraege"]
    erwartet = sum(e["strom"] is not None for e in eintraege) + sum(
        e["gas"] is not None for e in eintraege
    )
    assert len(ablesungen) == erwartet

    # Zweiter Start (und Löschen aller Ablesungen) importiert nicht erneut
    with verbinden(app.config["DATABASE"]) as conn:
        conn.execute("DELETE FROM ablesung")
    _app(daten_dir)
    with verbinden(app.config["DATABASE"]) as conn:
        assert repo.ablesungen(conn) == []
        assert ablesungen_importieren(conn, daten_dir / "verbrauch.json") == erwartet
        assert ablesungen_importieren(conn, daten_dir / "verbrauch.json") == 0  # idempotent
    assert (daten_dir / "verbrauch.json").read_text() == FIXTURE.read_text()  # Original unverändert


def _alte_deltas(eintraege, medium):
    """Nachbau der Δ-Berechnung aus app.py (Version 1): nur zum direkten Vorgänger."""
    werte = []
    for vorher, aktuell in pairwise(eintraege):
        if aktuell[medium] is not None and vorher[medium] is not None:
            werte.append(aktuell[medium] - vorher[medium])
    return werte


def test_kein_verbrauch_geht_mehr_verloren(daten_dir):
    """In V1 fehlten Intervalle, wenn dazwischen nur das andere Medium abgelesen wurde."""
    app = _app(daten_dir)
    eintraege = sorted(json.loads(FIXTURE.read_text())["eintraege"], key=lambda e: e["datum"])
    tabellen = app.test_client().get("/api/ablesungen").get_json()
    for medium in ("strom", "gas"):
        werte = [e[medium] for e in eintraege if e[medium] is not None]
        gesamt = werte[-1] - werte[0]
        neu = sum(z["differenz"] for z in tabellen[medium] if z["differenz"] is not None)
        assert neu == pytest.approx(gesamt)
        alt = sum(_alte_deltas(eintraege, medium))
        assert alt < gesamt  # V1 hat Verbrauch unterschlagen
