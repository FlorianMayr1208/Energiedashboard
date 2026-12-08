"""Hochrechnung des Verbrauchs bis Periodenende und Kostenprognose."""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .berechnung import TagesWert
from .modelle import Tarif
from .zeit import tage_bereich


@dataclass(frozen=True)
class Prognose:
    von: date
    bis: date
    gemessen_kwh: float
    abgedeckt_tage: float
    geschaetzt_kwh: float
    methode: str  # "hgt-modell" oder "durchschnitt"
    kosten_eur: float | None = None
    teilbetraege_eur: float | None = None
    hinweise: list[str] = field(default_factory=list)

    @property
    def tage(self) -> int:
        return (self.bis - self.von).days + 1

    @property
    def gesamt_kwh(self) -> float:
        return self.gemessen_kwh + self.geschaetzt_kwh

    @property
    def saldo_eur(self) -> float | None:
        """Positiv = Nachzahlung, negativ = Gutschrift."""
        if self.kosten_eur is None or self.teilbetraege_eur is None:
            return None
        return self.kosten_eur - self.teilbetraege_eur


def tarif_am(tarife: list[Tarif], tag: date) -> Tarif | None:
    """Jüngster Tarif mit gueltig_ab ≤ tag; vor dem ersten Tarif gilt der erste (beste Annahme)."""
    if not tarife:
        return None
    gueltig = tarife[0]
    for t in tarife:
        if t.gueltig_ab > tag:
            break
        gueltig = t
    return gueltig


def prognose(
    reihe: dict[date, TagesWert],
    von: date,
    bis: date,
    tageswert: Callable[[date], float],
    tarife: list[Tarif],
    methode: str,
) -> Prognose:
    """Gemessener Verbrauch + Schätzung für jeden nicht durch Ablesungen belegten Tagesanteil.

    Kosten je Tag: kWh × Arbeitspreis + Grundpreis/Tage des Jahres.
    Teilbeträge je Tag: Teilbetrag × Anzahl pro Jahr / Tage des Jahres.
    """
    preise = sorted((t for t in tarife if t.hat_preise), key=lambda t: t.gueltig_ab)
    gemessen = abgedeckt = geschaetzt = 0.0
    kosten = teilbetraege = 0.0
    teilbetrag_fehlt = False
    hinweise: list[str] = []

    for tag in tage_bereich(von, bis):
        wert = reihe.get(tag) or TagesWert()
        rest = (1.0 - wert.abdeckung) * tageswert(tag)
        gemessen += wert.kwh
        abgedeckt += wert.abdeckung
        geschaetzt += rest

        tarif = tarif_am(preise, tag)
        if tarif is None:
            continue
        jahrestage = 366 if calendar.isleap(tag.year) else 365
        kosten += (wert.kwh + rest) * tarif.arbeitspreis_ct_kwh / 100
        kosten += (tarif.grundpreis_eur_jahr or 0.0) / jahrestage
        if tarif.teilbetrag_eur_monat is None:
            teilbetrag_fehlt = True
        else:
            teilbetraege += tarif.teilbetrag_eur_monat * tarif.teilbetraege_pro_jahr / jahrestage

    if not preise:
        hinweise.append("Kein Tarif mit Arbeitspreis hinterlegt – keine Kostenprognose.")
    elif teilbetrag_fehlt:
        hinweise.append("Teilbetrag fehlt im Tarif – Nachzahlung/Gutschrift nicht berechenbar.")

    return Prognose(
        von=von,
        bis=bis,
        gemessen_kwh=gemessen,
        abgedeckt_tage=abgedeckt,
        geschaetzt_kwh=geschaetzt,
        methode=methode,
        kosten_eur=kosten if preise else None,
        teilbetraege_eur=teilbetraege if preise and not teilbetrag_fehlt else None,
        hinweise=hinweise,
    )
