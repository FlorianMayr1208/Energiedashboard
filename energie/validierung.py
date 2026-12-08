"""Prüfen und Umwandeln von Benutzereingaben. Fehler → `Ungueltig` (wird zu HTTP 400)."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .modelle import MEDIEN
from .zeit import TZ, parse_zeitpunkt


class Ungueltig(ValueError):
    pass


_ZAHL = re.compile(r"[+-]?\d+(\.\d+)?")


def parse_zahl_text(text: str) -> float:
    """Versteht 12345,67 · 12.345,67 · 12345.67 · 12,345.67 · 12 345,67.

    Ein einzelner Punkt gilt als Dezimaltrennzeichen (12.345 = zwölf Komma …);
    Verwechslungen fängt die Plausibilitätsprüfung gegen die Vorablesung ab.
    """
    t = text.strip()
    for zeichen in (" ", " ", " ", "'"):
        t = t.replace(zeichen, "")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", "") if t.count(",") > 1 else t.replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    if not _ZAHL.fullmatch(t):
        raise ValueError(text)
    return float(t)


def _leer(wert: object) -> bool:
    return wert is None or (isinstance(wert, str) and not wert.strip())


def zahl(
    wert: object, feld: str, pflicht: bool = False, minimum: float | None = None
) -> float | None:
    if _leer(wert):
        if pflicht:
            raise Ungueltig(f"{feld} fehlt.")
        return None
    if isinstance(wert, bool):
        raise Ungueltig(f"{feld}: ungültiger Wert.")
    try:
        x = float(wert) if isinstance(wert, int | float) else parse_zahl_text(str(wert))
    except ValueError:
        raise Ungueltig(f"{feld}: „{wert}“ ist keine gültige Zahl.") from None
    if not math.isfinite(x):
        raise Ungueltig(f"{feld}: ungültiger Wert.")
    if minimum is not None and x < minimum:
        raise Ungueltig(f"{feld} muss mindestens {minimum:g} sein.")
    return x


def ganzzahl(wert: object, feld: str, minimum: int, maximum: int, standard: int) -> int:
    if _leer(wert):
        return standard
    x = zahl(wert, feld)
    if x is None or x != int(x) or not minimum <= x <= maximum:
        raise Ungueltig(f"{feld} muss eine ganze Zahl zwischen {minimum} und {maximum} sein.")
    return int(x)


def datum(wert: object, feld: str) -> date:
    if _leer(wert):
        raise Ungueltig(f"{feld} fehlt.")
    try:
        return date.fromisoformat(str(wert).strip()[:10])
    except ValueError:
        raise Ungueltig(f"{feld}: „{wert}“ ist kein gültiges Datum (JJJJ-MM-TT).") from None


def zeitpunkt(wert: object, feld: str = "Zeitpunkt", tz: ZoneInfo = TZ) -> datetime | None:
    if _leer(wert):
        return None
    try:
        return parse_zeitpunkt(str(wert), tz)
    except ValueError:
        raise Ungueltig(f"{feld}: „{wert}“ ist kein gültiger Zeitpunkt.") from None


def text(wert: object, max_laenge: int = 500) -> str | None:
    if _leer(wert):
        return None
    return str(wert).strip()[:max_laenge]


def medium(wert: object) -> str:
    if wert not in MEDIEN:
        raise Ungueltig("Medium muss „strom“ oder „gas“ sein.")
    return str(wert)


def wahrheitswert(wert: object) -> bool:
    if isinstance(wert, str):
        return wert.strip().lower() in ("1", "true", "ja", "on")
    return bool(wert)
