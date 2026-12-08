from __future__ import annotations

import math
from datetime import date, datetime, timedelta

import pytest

from energie import create_app
from energie.modelle import Ablesung
from energie.zeit import TZ, als_utc


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "DATA_DIR": tmp_path,
            "DATABASE": tmp_path / "test.db",
            "LEGACY_JSON": tmp_path / "verbrauch.json",
            "BACKUP_DIR": tmp_path / "backups",
            "STARTDATEN_IMPORT": False,
        }
    )
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


def lokal(text: str) -> datetime:
    """'2025-01-01 12:00' als Wiener Lokalzeit → UTC."""
    return als_utc(datetime.fromisoformat(text), TZ)


def ablesung(medium: str, zeit: str, stand: float, **kw) -> Ablesung:
    return Ablesung(medium=medium, zeitpunkt=lokal(zeit), stand=stand, **kw)


def synthetische_temperaturen(von: date, bis: date) -> dict[date, float]:
    """Jahresgang: ca. 0 °C Mitte Jänner, ca. 20 °C Mitte Juli, plus deterministisches Rauschen."""
    werte = {}
    d = von
    while d <= bis:
        tag = d.timetuple().tm_yday
        basis = 10 - 10 * math.cos(2 * math.pi * (tag - 15) / 365.25)
        rauschen = 3 * math.sin(d.toordinal() * 0.7) + 1.5 * math.sin(d.toordinal() * 0.13)
        werte[d] = basis + rauschen
        d += timedelta(days=1)
    return werte
