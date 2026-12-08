"""Konfiguration: absolute Pfade statt CWD-abhängiger relativer Pfade."""

from __future__ import annotations

import os
from pathlib import Path

PROJEKT_DIR = Path(__file__).resolve().parent.parent


def standard_config() -> dict:
    """Standardwerte. ENERGIE_DATA_DIR überschreibt das Datenverzeichnis (z.B. systemd)."""
    data_dir = Path(os.environ.get("ENERGIE_DATA_DIR", PROJEKT_DIR / "data")).resolve()
    return {
        "DATA_DIR": data_dir,
        "DATABASE": data_dir / "energie.db",
        "LEGACY_JSON": data_dir / "verbrauch.json",
        "BACKUP_DIR": data_dir / "backups",
        "BACKUP_BEHALTEN": 30,
        # Beim ersten Start: bisher hart codierte Abrechnungen + alte verbrauch.json übernehmen
        "STARTDATEN_IMPORT": True,
        # Jahre an Wetterdaten für die Klima-Normalwerte der Heizgradtage
        "WETTER_JAHRE": 20,
    }
