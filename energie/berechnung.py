"""Berechnungskern: reine Funktionen ohne I/O.

Grundidee: Aus den Ablesungen eines Zählers entstehen Intervalle. Der Verbrauch
jedes Intervalls wird zeitanteilig auf Kalendertage verteilt (Tagesreihe). Alle
Perioden- und Monatswerte sind Summen über diese Tagesreihe; die Abdeckung
sagt, welcher Anteil eines Tages tatsächlich durch Ablesungen belegt ist.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from statistics import median
from zoneinfo import ZoneInfo

from .modelle import STANDARD_BRENNWERT, STANDARD_ZUSTANDSZAHL, Ablesung, Abrechnung, Tarif
from .zeit import TZ, add_jahre, lokales_datum, tage_bereich, tagesbeginn

SEKUNDEN_PRO_TAG = 86400.0
AUFLOESUNGEN = ("tag", "woche", "monat")

FaktorFunktion = Callable[[datetime], float]


# ------------------------------------------------------------------ Intervalle


@dataclass(frozen=True)
class Intervall:
    medium: str
    start: datetime
    ende: datetime
    menge: float  # Differenz in Zählereinheit (kWh bzw. m³)
    faktor: float  # kWh je Zählereinheit
    ende_id: int | None = None

    @property
    def tage(self) -> float:
        return (self.ende - self.start).total_seconds() / SEKUNDEN_PRO_TAG

    @property
    def kwh(self) -> float:
        return self.menge * self.faktor

    @property
    def kwh_pro_tag(self) -> float:
        return self.kwh / self.tage


def gas_faktor_funktion(tarife: Iterable[Tarif], tz: ZoneInfo = TZ) -> FaktorFunktion:
    """Brennwert × Zustandszahl des am jeweiligen Tag gültigen Tarifs."""
    faktoren = sorted(
        (t.gueltig_ab, t.gas_faktor) for t in tarife if t.medium == "gas" and t.gas_faktor
    )
    if not faktoren:
        konstant = STANDARD_BRENNWERT * STANDARD_ZUSTANDSZAHL
        return lambda _t: konstant

    def faktor_am(zeitpunkt: datetime) -> float:
        tag = lokales_datum(zeitpunkt, tz)
        wert = faktoren[0][1]  # vor dem ersten Tarif: frühesten verwenden
        for ab, faktor in faktoren:
            if ab > tag:
                break
            wert = faktor
        return wert

    return faktor_am


def faktor_funktion(medium: str, tarife: Iterable[Tarif], tz: ZoneInfo = TZ) -> FaktorFunktion:
    if medium == "strom":
        return lambda _t: 1.0
    return gas_faktor_funktion(tarife, tz)


def intervalle(ablesungen: Iterable[Ablesung], faktor_am: FaktorFunktion) -> list[Intervall]:
    """Intervalle zwischen aufeinanderfolgenden Ablesungen *eines* Zählers.

    Lücken in anderen Medien spielen keine Rolle mehr (Fehler der Version 1).
    Bei einem Zählertausch entsteht nur dann ein Intervall, wenn der Endstand
    des alten Zählers bekannt ist.
    """
    sortiert = sorted(ablesungen, key=lambda a: a.zeitpunkt)
    ergebnis: list[Intervall] = []
    for vorher, aktuell in pairwise(sortiert):
        if aktuell.neuer_zaehler:
            if aktuell.endstand_alt is None:
                continue
            menge = aktuell.endstand_alt - vorher.stand
        else:
            menge = aktuell.stand - vorher.stand
        mitte = vorher.zeitpunkt + (aktuell.zeitpunkt - vorher.zeitpunkt) / 2
        ergebnis.append(
            Intervall(
                medium=aktuell.medium,
                start=vorher.zeitpunkt,
                ende=aktuell.zeitpunkt,
                menge=menge,
                faktor=faktor_am(mitte),
                ende_id=aktuell.id,
            )
        )
    return ergebnis


def median_kwh_pro_tag(ivs: list[Intervall], letzte: int = 10) -> float | None:
    """Typischer Tagesverbrauch der letzten Intervalle (mind. 1 Tag lang)."""
    werte = [iv.kwh_pro_tag for iv in ivs if iv.tage >= 1][-letzte:]
    return median(werte) if werte else None


# ---------------------------------------------------------------- Tagesreihe


@dataclass
class TagesWert:
    kwh: float = 0.0
    abdeckung: float = 0.0  # Anteil des Tages, der durch Ablesungen belegt ist (0…1)


def tagesanteile(
    start: datetime, ende: datetime, tz: ZoneInfo = TZ
) -> Iterator[tuple[date, float, float]]:
    """(lokaler Tag, überlappende Sekunden, Länge des Tages in Sekunden) – Sommerzeit-sicher."""
    tag = lokales_datum(start, tz)
    while True:
        t0, t1 = tagesbeginn(tag, tz), tagesbeginn(tag + timedelta(days=1), tz)
        a, b = max(start, t0), min(ende, t1)
        if b > a:
            yield tag, (b - a).total_seconds(), (t1 - t0).total_seconds()
        if t1 >= ende:
            return
        tag += timedelta(days=1)


def tagesreihe(ivs: Iterable[Intervall], tz: ZoneInfo = TZ) -> dict[date, TagesWert]:
    """Verteilt jedes Intervall zeitanteilig auf Kalendertage. Summe bleibt erhalten."""
    reihe: dict[date, TagesWert] = {}
    for iv in ivs:
        dauer = (iv.ende - iv.start).total_seconds()
        if dauer <= 0:
            continue
        kwh = iv.kwh
        for tag, sekunden, laenge in tagesanteile(iv.start, iv.ende, tz):
            wert = reihe.setdefault(tag, TagesWert())
            wert.kwh += kwh * sekunden / dauer
            wert.abdeckung = min(1.0, wert.abdeckung + sekunden / laenge)
    return dict(sorted(reihe.items()))


def bucket_start(tag: date, aufloesung: str) -> date:
    if aufloesung == "woche":
        return tag - timedelta(days=tag.weekday())
    if aufloesung == "monat":
        return tag.replace(day=1)
    return tag


def bucket_ende(start: date, aufloesung: str) -> date:
    if aufloesung == "woche":
        return start + timedelta(days=6)
    if aufloesung == "monat":
        naechster = date(start.year + start.month // 12, start.month % 12 + 1, 1)
        return naechster - timedelta(days=1)
    return start


def aggregiere(reihe: dict[date, TagesWert], aufloesung: str) -> list[dict]:
    """Summiert die Tagesreihe nach Tag, Woche (ab Montag) oder Monat."""
    if aufloesung not in AUFLOESUNGEN:
        raise ValueError(f"Unbekannte Auflösung: {aufloesung}")
    buckets: dict[date, list[float]] = {}
    for tag, wert in reihe.items():
        summe = buckets.setdefault(bucket_start(tag, aufloesung), [0.0, 0.0])
        summe[0] += wert.kwh
        summe[1] += wert.abdeckung
    ergebnis = []
    for start, (kwh, abgedeckt) in buckets.items():
        ende = bucket_ende(start, aufloesung)
        tage = (ende - start).days + 1
        ergebnis.append(
            {
                "von": start.isoformat(),
                "bis": ende.isoformat(),
                "kwh": kwh,
                "abgedeckt_tage": abgedeckt,
                "vollstaendig": abgedeckt >= tage - 1e-6,
            }
        )
    return ergebnis


def summe_nach(werte: dict[date, float], aufloesung: str) -> dict[str, float]:
    """Einfache Summe beliebiger Tageswerte (z.B. Heizgradtage) je Bucket."""
    ergebnis: dict[str, float] = {}
    for tag, wert in werte.items():
        schluessel = bucket_start(tag, aufloesung).isoformat()
        ergebnis[schluessel] = ergebnis.get(schluessel, 0.0) + wert
    return ergebnis


# ------------------------------------------------------------------- Perioden


@dataclass(frozen=True)
class PeriodenSumme:
    von: date
    bis: date
    kwh: float
    abgedeckt_tage: float

    @property
    def tage(self) -> int:
        return (self.bis - self.von).days + 1

    @property
    def abdeckung(self) -> float:
        return self.abgedeckt_tage / self.tage

    @property
    def kwh_pro_tag(self) -> float | None:
        return self.kwh / self.abgedeckt_tage if self.abgedeckt_tage > 0 else None


def periodensumme(reihe: dict[date, TagesWert], von: date, bis: date) -> PeriodenSumme:
    kwh = abgedeckt = 0.0
    for tag in tage_bereich(von, bis):
        wert = reihe.get(tag)
        if wert:
            kwh += wert.kwh
            abgedeckt += wert.abdeckung
    return PeriodenSumme(von, bis, kwh, abgedeckt)


def gewichtete_summe(
    reihe: dict[date, TagesWert], von: date, bis: date, wert: Callable[[date], float]
) -> float:
    """Σ wert(Tag) × Abdeckung(Tag) – z.B. Heizgradtage genau der gemessenen Zeit."""
    return sum(wert(t) * reihe[t].abdeckung for t in tage_bereich(von, bis) if t in reihe)


def laufende_periode(
    abrechnungen: list[Abrechnung], erste_ablesung: date | None, heute: date
) -> tuple[date, date] | None:
    """Abrechnungsjahr, in dem `heute` liegt – verankert am Ende der letzten Abrechnung.

    Fehlt die jüngste Abrechnung noch, wird in Jahresschritten weitergezählt.
    """
    if abrechnungen:
        start = max(a.bis for a in abrechnungen) + timedelta(days=1)
    elif erste_ablesung:
        start = erste_ablesung
    else:
        return None
    while add_jahre(start, 1) <= heute:
        start = add_jahre(start, 1)
    return start, add_jahre(start, 1) - timedelta(days=1)


def offene_perioden(
    abrechnungen: list[Abrechnung], erste_ablesung: date | None, laufend_von: date
) -> list[tuple[date, date]]:
    """Abgeschlossene Jahre ohne Abrechnung (nach der letzten bzw. ab der ersten Ablesung)."""
    if abrechnungen:
        start = max(a.bis for a in abrechnungen) + timedelta(days=1)
    elif erste_ablesung:
        start = erste_ablesung
    else:
        return []
    perioden = []
    while start < laufend_von:
        ende = add_jahre(start, 1) - timedelta(days=1)
        perioden.append((start, ende))
        start = ende + timedelta(days=1)
    return perioden


def gewichteter_schnitt(werte: Iterable[tuple[float, float]]) -> float | None:
    """Σ kWh / Σ Tage statt Mittelwert der Tagesschnitte (Fehler der Version 1)."""
    kwh = tage = 0.0
    for k, t in werte:
        kwh += k
        tage += t
    return kwh / tage if tage > 0 else None


def prozent_differenz(aktuell: float | None, referenz: float | None) -> float | None:
    if aktuell is None or not referenz:
        return None
    return (aktuell - referenz) / referenz * 100


# ---------------------------------------------------------- Plausibilität


@dataclass
class Pruefung:
    fehler: list[str]
    warnungen: list[str]


def zahl_de(x: float, stellen: int = 1) -> str:
    text = f"{x:,.{stellen}f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def pruefe_ablesung(
    neu: Ablesung,
    bestehende: list[Ablesung],
    faktor_am: FaktorFunktion,
    jetzt: datetime,
    tz: ZoneInfo = TZ,
) -> Pruefung:
    """`bestehende`: Ablesungen desselben Zählers ohne den gerade bearbeiteten Eintrag."""
    fehler: list[str] = []
    warnungen: list[str] = []
    einheit = "kWh" if neu.medium == "strom" else "m³"
    name = "Stromzähler" if neu.medium == "strom" else "Gaszähler"

    if neu.zeitpunkt > jetzt + timedelta(minutes=5):
        fehler.append("Der Zeitpunkt liegt in der Zukunft.")

    sortiert = sorted(bestehende, key=lambda a: a.zeitpunkt)
    if any(a.zeitpunkt == neu.zeitpunkt for a in sortiert):
        fehler.append(f"Für den {name} gibt es zu diesem Zeitpunkt bereits eine Ablesung.")
    vorher = next((a for a in reversed(sortiert) if a.zeitpunkt < neu.zeitpunkt), None)
    nachher = next((a for a in sortiert if a.zeitpunkt > neu.zeitpunkt), None)

    def datum(a: Ablesung) -> str:
        return a.zeitpunkt.astimezone(tz).strftime("%d.%m.%Y")

    vergleichsstand = neu.endstand_alt if neu.neuer_zaehler else neu.stand
    if vorher and vergleichsstand is not None and vergleichsstand < vorher.stand:
        if neu.neuer_zaehler:
            fehler.append(
                f"Der Endstand des alten {name}s ({zahl_de(vergleichsstand)} {einheit}) ist kleiner"
                f" als die vorherige Ablesung ({zahl_de(vorher.stand)} {einheit}"
                f" am {datum(vorher)})."
            )
        else:
            fehler.append(
                f"{name}: {zahl_de(neu.stand)} {einheit} ist kleiner als die vorherige Ablesung"
                f" ({zahl_de(vorher.stand)} {einheit} am {datum(vorher)}). Tippfehler – oder wurde"
                " der Zähler getauscht?"
            )
    if nachher and not nachher.neuer_zaehler and nachher.stand < neu.stand:
        fehler.append(
            f"{name}: {zahl_de(neu.stand)} {einheit} ist größer als die nachfolgende Ablesung"
            f" ({zahl_de(nachher.stand)} {einheit} am {datum(nachher)})."
        )

    if not fehler and vorher and vergleichsstand is not None:
        probe = Ablesung(neu.medium, neu.zeitpunkt, vergleichsstand)
        neues = intervalle([vorher, probe], faktor_am)[0]
        typisch = median_kwh_pro_tag(intervalle(sortiert, faktor_am))
        if typisch and neues.tage >= 1 and neues.kwh_pro_tag > 3 * typisch:
            warnungen.append(
                f"{name}: {zahl_de(neues.kwh_pro_tag)} kWh/Tag seit der letzten Ablesung – mehr als"
                f" dreimal so viel wie üblich ({zahl_de(typisch)} kWh/Tag). Stimmt der Wert?"
            )
    return Pruefung(fehler, warnungen)
