"""Zeit-Helfer.

Intern wird ausschließlich mit UTC-Zeitpunkten gerechnet (Subtraktion zweier
lokaler Zeitpunkte derselben Zone ignoriert in Python die Sommerzeit). Lokale
Zeit (Europe/Vienna) wird nur für Tagesgrenzen und Ein-/Ausgabe verwendet.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Vienna")


def jetzt() -> datetime:
    return datetime.now(UTC)


def heute(tz: ZoneInfo = TZ) -> date:
    return datetime.now(tz).date()


def als_utc(dt: datetime, tz: ZoneInfo = TZ) -> datetime:
    """Naive Zeitpunkte gelten als Lokalzeit."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(UTC)


def parse_zeitpunkt(text: str, tz: ZoneInfo = TZ) -> datetime:
    """ISO 8601 (mit oder ohne Offset, auch 'YYYY-MM-DD HH:MM[:SS]') → UTC."""
    return als_utc(datetime.fromisoformat(text.strip()), tz)


def zu_db(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def aus_db(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def iso_lokal(dt: datetime, tz: ZoneInfo = TZ) -> str:
    return dt.astimezone(tz).isoformat(timespec="seconds")


def lokales_datum(dt: datetime, tz: ZoneInfo = TZ) -> date:
    return dt.astimezone(tz).date()


def tagesbeginn(d: date, tz: ZoneInfo = TZ) -> datetime:
    """Lokale Mitternacht von `d` als UTC-Zeitpunkt."""
    return datetime.combine(d, time(0), tzinfo=tz).astimezone(UTC)


def add_jahre(d: date, jahre: int) -> date:
    try:
        return d.replace(year=d.year + jahre)
    except ValueError:  # 29. Februar
        return d.replace(year=d.year + jahre, day=28)


def tage_bereich(von: date, bis: date):
    """Alle Tage von `von` bis einschließlich `bis`."""
    d = von
    while d <= bis:
        yield d
        d += timedelta(days=1)
