"""Übernahme der Version-1-Daten: verbrauch.json und im Code hart verdrahtete Abrechnungen."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import repo
from .modelle import STANDARD_BRENNWERT, STANDARD_ZUSTANDSZAHL, Ablesung, Abrechnung, Tarif
from .zeit import TZ, als_utc, jetzt, zu_db

# Aus app.py (HISTORISCHE_DATEN_STROM / HISTORISCHE_DATEN_GAS) der Version 1
HISTORISCHE_ABRECHNUNGEN = [
    Abrechnung("strom", date(2022, 3, 23), date(2023, 3, 6), 1448.00),
    Abrechnung("strom", date(2023, 3, 7), date(2024, 3, 17), 1547.00),
    Abrechnung("strom", date(2024, 3, 18), date(2025, 3, 17), 1591.01),
    Abrechnung("gas", date(2022, 3, 23), date(2023, 3, 6), 7391.00),
    Abrechnung("gas", date(2023, 3, 7), date(2024, 3, 4), 7713.00),
    Abrechnung("gas", date(2024, 3, 5), date(2025, 3, 3), 9719.00),
]

STANDARD_GASTARIF = Tarif(
    medium="gas",
    gueltig_ab=date(2022, 3, 23),
    brennwert=STANDARD_BRENNWERT,
    zustandszahl=STANDARD_ZUSTANDSZAHL,
    notiz="Umrechnung aus Version 1",
)

FLAG = "startdaten_importiert"


def lese_alte_json(pfad: Path, tz: ZoneInfo = TZ) -> list[Ablesung]:
    """Ein alter Eintrag mit Strom und Gas wird zu zwei Ablesungen."""
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    ergebnis: list[Ablesung] = []
    for eintrag in daten.get("eintraege", []):
        zeitpunkt = als_utc(datetime.strptime(eintrag["datum"], "%Y-%m-%d %H:%M:%S"), tz)
        for medium in ("strom", "gas"):
            wert = eintrag.get(medium)
            if wert is not None:
                ergebnis.append(Ablesung(medium=medium, zeitpunkt=zeitpunkt, stand=float(wert)))
    return ergebnis


def ablesungen_importieren(conn: sqlite3.Connection, pfad: Path, tz: ZoneInfo = TZ) -> int:
    """Idempotent: bereits vorhandene Zeitpunkte werden übersprungen."""
    neu = 0
    for a in lese_alte_json(pfad, tz):
        if repo.ablesung_anlegen(conn, a, ignorieren=True):
            neu += 1
    return neu


def startdaten_importieren(conn: sqlite3.Connection, legacy_json: Path) -> dict | None:
    """Einmalig beim ersten Start; ein Flag verhindert späteren Doppelimport."""
    if repo.einstellung(conn, FLAG):
        return None
    with conn:
        abrechnungen = sum(
            1 for a in HISTORISCHE_ABRECHNUNGEN if repo.abrechnung_anlegen(conn, a, ignorieren=True)
        )
        tarife = 1 if repo.tarif_anlegen(conn, STANDARD_GASTARIF, ignorieren=True) else 0
        ablesungen = 0
        if legacy_json.exists() and not repo.ablesungen(conn):
            ablesungen = ablesungen_importieren(conn, legacy_json)
        repo.einstellung_setzen(conn, FLAG, zu_db(jetzt()))
    return {"abrechnungen": abrechnungen, "tarife": tarife, "ablesungen": ablesungen}
