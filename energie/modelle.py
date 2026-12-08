"""Datenmodelle (unveränderlich, ohne Abhängigkeit zu Flask oder SQLite)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

MEDIEN = ("strom", "gas")
EINHEIT = {"strom": "kWh", "gas": "m³"}

# Bisheriger Standard-Umrechnungsfaktor Gas (m³ → kWh), falls kein Tarif hinterlegt ist
STANDARD_BRENNWERT = 11.493
STANDARD_ZUSTANDSZAHL = 0.947


@dataclass(frozen=True)
class Ablesung:
    medium: str
    zeitpunkt: datetime  # UTC
    stand: float
    id: int | None = None
    # Erste Ablesung eines neuen Zählers: kein Verbrauch über die Grenze hinweg,
    # außer der Endstand des alten Zählers ist bekannt.
    neuer_zaehler: bool = False
    endstand_alt: float | None = None
    notiz: str | None = None


@dataclass(frozen=True)
class Abrechnung:
    medium: str
    von: date  # inklusive
    bis: date  # inklusive
    verbrauch_kwh: float
    id: int | None = None
    verbrauch_m3: float | None = None
    kosten_brutto: float | None = None
    notiz: str | None = None

    @property
    def tage(self) -> int:
        return (self.bis - self.von).days + 1

    @property
    def kwh_pro_tag(self) -> float:
        return self.verbrauch_kwh / self.tage


@dataclass(frozen=True)
class Tarif:
    medium: str
    gueltig_ab: date
    id: int | None = None
    arbeitspreis_ct_kwh: float | None = None  # brutto, inkl. Netz und Abgaben
    grundpreis_eur_jahr: float | None = None  # brutto, alle Pauschalen zusammen
    teilbetrag_eur_monat: float | None = None
    teilbetraege_pro_jahr: int = 12
    brennwert: float | None = None  # nur Gas
    zustandszahl: float | None = None  # nur Gas
    notiz: str | None = None

    @property
    def hat_preise(self) -> bool:
        return self.arbeitspreis_ct_kwh is not None

    @property
    def gas_faktor(self) -> float | None:
        if self.brennwert is None or self.zustandszahl is None:
            return None
        return self.brennwert * self.zustandszahl
