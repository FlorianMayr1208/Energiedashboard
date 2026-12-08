"""Tagesmitteltemperaturen von Open-Meteo (kostenlos, ohne API-Key) – Cache in SQLite.

Das Dashboard liest nur den Cache. Aktualisiert wird per `flask wetter-update`
(systemd-Timer) oder über den Button in der Verwaltung.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import repo
from .zeit import jetzt, zu_db

ARCHIV_URL = "https://archive-api.open-meteo.com/v1/archive"
AKTUELL_URL = "https://api.open-meteo.com/v1/forecast"
GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
ZEITZONE = "Europe/Vienna"
NACHLAUF_TAGE = 10  # Archiv hinkt einige Tage nach, diese Tage erneut abfragen


class WetterFehler(RuntimeError):
    pass


def _get_json(url: str, params: dict, timeout: float = 30) -> dict:
    anfrage = Request(f"{url}?{urlencode(params)}", headers={"User-Agent": "energiedashboard/2"})
    try:
        with urlopen(anfrage, timeout=timeout) as antwort:
            return json.load(antwort)
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise WetterFehler(f"Open-Meteo nicht erreichbar: {exc}") from exc


def _tageswerte(antwort: dict) -> list[tuple[date, float]]:
    daily = antwort.get("daily") or {}
    return [
        (date.fromisoformat(tag), float(t))
        for tag, t in zip(daily.get("time", []), daily.get("temperature_2m_mean", []), strict=False)
        if t is not None
    ]


def hole_archiv(lat: float, lon: float, von: date, bis: date) -> list[tuple[date, float]]:
    return _tageswerte(
        _get_json(
            ARCHIV_URL,
            {
                "latitude": lat,
                "longitude": lon,
                "start_date": von.isoformat(),
                "end_date": bis.isoformat(),
                "daily": "temperature_2m_mean",
                "timezone": ZEITZONE,
            },
            timeout=60,
        )
    )


def hole_aktuell(lat: float, lon: float, tage_zurueck: int = 14) -> list[tuple[date, float]]:
    return _tageswerte(
        _get_json(
            AKTUELL_URL,
            {
                "latitude": lat,
                "longitude": lon,
                "daily": "temperature_2m_mean",
                "past_days": tage_zurueck,
                "forecast_days": 1,
                "timezone": ZEITZONE,
            },
        )
    )


def ort_suchen(name: str, anzahl: int = 6) -> list[dict]:
    antwort = _get_json(
        GEO_URL, {"name": name, "count": anzahl, "language": "de", "format": "json"}
    )
    return [
        {
            "name": r.get("name"),
            "region": ", ".join(x for x in (r.get("admin1"), r.get("country")) if x),
            # auf Ortsebene runden – genauer ist für Heizgradtage nicht nötig
            "lat": round(r["latitude"], 2),
            "lon": round(r["longitude"], 2),
        }
        for r in antwort.get("results", []) or []
    ]


def standort(conn: sqlite3.Connection) -> tuple[float, float, str] | None:
    e = repo.einstellungen(conn)
    if "ort_lat" not in e or "ort_lon" not in e:
        return None
    return float(e["ort_lat"]), float(e["ort_lon"]), e.get("ort_name", "")


def aktualisieren(conn: sqlite3.Connection, heute: date, jahre: int = 20) -> dict:
    """Lädt fehlende Archivtage (beim ersten Mal `jahre` Jahre) und die letzten Tage vorläufig."""
    ort = standort(conn)
    if ort is None:
        raise WetterFehler("Kein Standort gesetzt.")
    lat, lon, _name = ort
    gestern = heute - timedelta(days=1)
    letzter = repo.letzter_archivtag(conn)
    von = letzter - timedelta(days=NACHLAUF_TAGE) if letzter else date(heute.year - jahre, 1, 1)
    archiv = hole_archiv(lat, lon, von, gestern) if von <= gestern else []
    aktuell = [(d, t) for d, t in hole_aktuell(lat, lon) if d <= gestern]
    with conn:
        repo.temperaturen_speichern(conn, archiv, "archiv")
        repo.temperaturen_speichern(conn, aktuell, "aktuell")
        repo.einstellung_setzen(conn, "wetter_aktualisiert", zu_db(jetzt()))
    return {"archiv_tage": len(archiv), "aktuelle_tage": len(aktuell), "von": von.isoformat()}
