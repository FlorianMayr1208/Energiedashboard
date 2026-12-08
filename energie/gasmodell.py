"""Heizgradtage und witterungsbereinigtes Gasmodell.

Modell:  kWh = a · Tage + b · HGT
    a = Grundlast in kWh/Tag (Warmwasser, Kochen – unabhängig vom Wetter)
    b = kWh je Heizgradtag
Geschätzt mit gewichteten kleinsten Quadraten (Gewicht 1/Tage, d.h. jeder Tag
zählt gleich viel – egal ob er in einem Wochen-Intervall oder in einer
Jahresabrechnung steckt). Geschlossene 2×2-Lösung, kein numpy nötig.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from .berechnung import Intervall, TagesWert, periodensumme, tagesanteile
from .modelle import Abrechnung
from .zeit import TZ, tage_bereich

MIN_BEOBACHTUNGEN = 4
TAGE_OHNE_ABRECHNUNGEN = 330  # ab so vielen Ablesetagen keine Abrechnungen mehr im Modell
GLAETTUNG_TAGE = 15


@dataclass(frozen=True)
class HgtParameter:
    """Österreichische Definition HGT 20/12 (Raumtemperatur 20 °C, Heizgrenze 12 °C)."""

    innen: float = 20.0
    heizgrenze: float = 12.0


def hgt(t_mittel: float, p: HgtParameter) -> float:
    return p.innen - t_mittel if t_mittel < p.heizgrenze else 0.0


def hgt_reihe(temperaturen: dict[date, float], p: HgtParameter) -> dict[date, float]:
    return {d: hgt(t, p) for d, t in temperaturen.items()}


def _kalendertag(d: date) -> tuple[int, int]:
    return (2, 28) if (d.month, d.day) == (2, 29) else (d.month, d.day)


def klima(
    hgt_tage: dict[date, float], glaettung: int = GLAETTUNG_TAGE
) -> dict[tuple[int, int], float]:
    """Mittlere Heizgradtage je Kalendertag, zirkulär geglättet. Leer ohne volles Jahr."""
    gesammelt: dict[tuple[int, int], list[float]] = defaultdict(list)
    for d, wert in hgt_tage.items():
        if (d.month, d.day) != (2, 29):
            gesammelt[(d.month, d.day)].append(wert)
    kalender = [date(2001, 1, 1) + timedelta(days=i) for i in range(365)]
    if any((t.month, t.day) not in gesammelt for t in kalender):
        return {}
    roh = [mean(gesammelt[(t.month, t.day)]) for t in kalender]
    halb = glaettung // 2
    return {
        (t.month, t.day): mean(roh[(i + k) % 365] for k in range(-halb, halb + 1))
        for i, t in enumerate(kalender)
    }


class Hgt:
    """Heizgradtage je Tag: gemessen, ersatzweise Klimamittel."""

    def __init__(self, tage: dict[date, float], klima_werte: dict[tuple[int, int], float]):
        self.tage = tage
        self.klima = klima_werte

    @property
    def verfuegbar(self) -> bool:
        return bool(self.klima)

    def norm(self, d: date) -> float:
        return self.klima[_kalendertag(d)]

    def ist(self, d: date) -> float:
        wert = self.tage.get(d)
        return wert if wert is not None else self.norm(d)

    def fehlende_tage(self, von: date, bis: date) -> int:
        return sum(1 for d in tage_bereich(von, bis) if d not in self.tage)


@dataclass(frozen=True)
class Beobachtung:
    tage: float
    hgt: float
    kwh: float
    quelle: str  # "ablesung" oder "abrechnung"


@dataclass(frozen=True)
class GasModell:
    grundlast: float  # kWh/Tag
    je_hgt: float  # kWh je Heizgradtag
    r2: float | None
    n: int
    status: str  # "ok" oder "vorlaeufig"

    def tageswert(self, hgt_tag: float) -> float:
        return self.grundlast + self.je_hgt * hgt_tag

    def bereinigen(self, kwh: float, hgt_ist: float, hgt_norm: float) -> float:
        """Verbrauch, als wäre das Wetter im selben Zeitraum durchschnittlich gewesen."""
        return kwh - self.je_hgt * (hgt_ist - hgt_norm)


def schaetze_modell(beobachtungen: list[Beobachtung]) -> GasModell | None:
    beob = [b for b in beobachtungen if b.tage > 0]
    if not beob:
        return None
    s_dd = s_dh = s_hh = s_dy = s_hy = 0.0
    for b in beob:
        w = 1.0 / b.tage
        s_dd += w * b.tage * b.tage
        s_dh += w * b.tage * b.hgt
        s_hh += w * b.hgt * b.hgt
        s_dy += w * b.tage * b.kwh
        s_hy += w * b.hgt * b.kwh
    if s_hh <= 0:
        return None  # keine Heiztage in den Daten – Heizanteil nicht schätzbar

    det = s_dd * s_hh - s_dh * s_dh
    if len(beob) >= MIN_BEOBACHTUNGEN and det > 1e-9 * s_dd * s_hh:
        a = (s_dy * s_hh - s_hy * s_dh) / det
        b_ = (s_dd * s_hy - s_dh * s_dy) / det
        if a < 0:
            a, b_ = 0.0, s_hy / s_hh
        elif b_ < 0:
            a, b_ = s_dy / s_dd, 0.0
        status = "ok"
    else:
        # zu wenige oder zu ähnliche Beobachtungen: reiner Heizgradtag-Ansatz
        a, b_ = 0.0, s_hy / s_hh
        status = "vorlaeufig"

    # Bestimmtheitsmaß auf Tagesraten, gewichtet mit der Länge
    gesamt_tage = sum(b.tage for b in beob)
    r_mittel = sum(b.kwh for b in beob) / gesamt_tage
    ss_res = ss_tot = 0.0
    for b in beob:
        r = b.kwh / b.tage
        r_dach = a + b_ * b.hgt / b.tage
        ss_res += b.tage * (r - r_dach) ** 2
        ss_tot += b.tage * (r - r_mittel) ** 2
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    return GasModell(a, b_, r2, len(beob), status)


def beobachtungen_aus_intervallen(
    ivs: list[Intervall], hgt_werte: Hgt, ab: datetime, tz: ZoneInfo = TZ
) -> list[Beobachtung]:
    ergebnis = []
    for iv in ivs:
        if iv.ende < ab or iv.tage < 0.5 or iv.kwh < 0:
            continue
        summe = 0.0
        vollstaendig = True
        for tag, sekunden, laenge in tagesanteile(iv.start, iv.ende, tz):
            wert = hgt_werte.tage.get(tag)
            if wert is None:
                vollstaendig = False
                break
            summe += wert * sekunden / laenge
        if vollstaendig:
            ergebnis.append(Beobachtung(iv.tage, summe, iv.kwh, "ablesung"))
    return ergebnis


def beobachtungen_aus_abrechnungen(
    abrechnungen: list[Abrechnung], hgt_werte: Hgt, ab: date, reihe: dict[date, TagesWert]
) -> list[Beobachtung]:
    """Abrechnungen nur, wenn ihr Zeitraum nicht ohnehin durch Ablesungen belegt ist."""
    ergebnis = []
    for a in abrechnungen:
        if a.bis < ab or hgt_werte.fehlende_tage(a.von, a.bis) > 0:
            continue
        if periodensumme(reihe, a.von, a.bis).abdeckung >= 0.5:
            continue
        summe = sum(hgt_werte.tage[d] for d in tage_bereich(a.von, a.bis))
        ergebnis.append(Beobachtung(a.tage, summe, a.verbrauch_kwh, "abrechnung"))
    return ergebnis
