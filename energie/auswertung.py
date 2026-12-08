"""Gesamtauswertung für das Dashboard – reine Funktion über bereits geladenen Daten."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import berechnung as b
from . import gasmodell as gm
from .modelle import EINHEIT, MEDIEN, Ablesung, Abrechnung, Tarif
from .prognose import Prognose, prognose
from .zeit import TZ, add_jahre, iso_lokal, lokales_datum, tage_bereich, tagesbeginn

MIN_TAGE_FUER_VERGLEICH = 14
MODELL_FENSTER_JAHRE = 3


@dataclass
class Eingangsdaten:
    ablesungen: list[Ablesung]
    abrechnungen: list[Abrechnung]
    tarife: list[Tarif]
    temperaturen: dict[date, float]
    hgt_parameter: gm.HgtParameter
    jetzt: datetime
    tz: ZoneInfo = TZ

    @property
    def heute(self) -> date:
        return lokales_datum(self.jetzt, self.tz)


def _r(x: float | None, stellen: int = 2) -> float | None:
    return None if x is None else round(x, stellen)


def _prognose_json(p: Prognose | None) -> dict | None:
    if p is None:
        return None
    return {
        "von": p.von.isoformat(),
        "bis": p.bis.isoformat(),
        "tage": p.tage,
        "gemessen_kwh": _r(p.gemessen_kwh, 1),
        "abgedeckt_tage": _r(p.abgedeckt_tage, 1),
        "geschaetzt_kwh": _r(p.geschaetzt_kwh, 1),
        "gesamt_kwh": _r(p.gesamt_kwh, 0),
        "methode": p.methode,
        "kosten_eur": _r(p.kosten_eur),
        "teilbetraege_eur": _r(p.teilbetraege_eur),
        "saldo_eur": _r(p.saldo_eur),
        "hinweise": p.hinweise,
    }


def ablesungstabelle(
    ablesungen: list[Ablesung], ivs: list[b.Intervall], tz: ZoneInfo = TZ
) -> list[dict]:
    """Ablesungen (neueste zuerst) mit Verbrauch seit der vorherigen Ablesung desselben Zählers."""
    nach_ende = {iv.ende_id: iv for iv in ivs}
    zeilen = []
    for a in sorted(ablesungen, key=lambda a: a.zeitpunkt, reverse=True):
        iv = nach_ende.get(a.id)
        zeilen.append(
            {
                "id": a.id,
                "medium": a.medium,
                "zeitpunkt": iso_lokal(a.zeitpunkt, tz),
                "stand": a.stand,
                "neuer_zaehler": a.neuer_zaehler,
                "endstand_alt": a.endstand_alt,
                "notiz": a.notiz,
                "differenz": _r(iv.menge, 3) if iv else None,
                "kwh": _r(iv.kwh) if iv else None,
                "tage": _r(iv.tage) if iv else None,
                "kwh_pro_tag": _r(iv.kwh_pro_tag) if iv and iv.tage > 0 else None,
            }
        )
    return zeilen


def _hgt_quelle(e: Eingangsdaten) -> gm.Hgt:
    tage = gm.hgt_reihe(e.temperaturen, e.hgt_parameter)
    return gm.Hgt(tage, gm.klima(tage))


def medium_auswerten(medium: str, e: Eingangsdaten, hgt: gm.Hgt, aufloesung: str) -> dict:
    tz, heute = e.tz, e.heute
    ablesungen = [a for a in e.ablesungen if a.medium == medium]
    abrechnungen = sorted((a for a in e.abrechnungen if a.medium == medium), key=lambda a: a.von)
    tarife = [t for t in e.tarife if t.medium == medium]
    ivs = b.intervalle(ablesungen, b.faktor_funktion(medium, e.tarife, tz))
    reihe = b.tagesreihe(ivs, tz)
    hinweise: list[str] = []

    # --- Gasmodell
    modell: gm.GasModell | None = None
    beobachtungen: list[gm.Beobachtung] = []
    if medium == "gas" and hgt.verfuegbar:
        ab = add_jahre(heute, -MODELL_FENSTER_JAHRE)
        beobachtungen = gm.beobachtungen_aus_intervallen(ivs, hgt, tagesbeginn(ab, tz), tz)
        # Abrechnungen nur, solange die Ablesungen noch kein ganzes Jahr abdecken –
        # danach beschreiben sie älteres Verhalten und verzerren eher.
        if sum(x.tage for x in beobachtungen) < gm.TAGE_OHNE_ABRECHNUNGEN:
            beobachtungen += gm.beobachtungen_aus_abrechnungen(abrechnungen, hgt, ab, reihe)
        modell = gm.schaetze_modell(beobachtungen)
        if modell and modell.status == "vorlaeufig":
            hinweise.append(
                "Gasmodell vorläufig: zu wenige Ablesungen für eine getrennte Schätzung von"
                " Grundlast und Heizanteil."
            )
    elif medium == "gas":
        hinweise.append(
            "Keine Wetterdaten: Gasvergleich ist saisonal verzerrt. Standort unter „Verwaltung“"
            " setzen und Wetter laden."
        )

    def bereinigt_pro_tag(
        von: date, bis: date, kwh: float, tage: float, gemessen: bool
    ) -> float | None:
        if modell is None or tage <= 0:
            return None
        if gemessen:
            h_ist = b.gewichtete_summe(reihe, von, bis, hgt.ist)
            h_norm = b.gewichtete_summe(reihe, von, bis, hgt.norm)
        else:
            h_ist = sum(hgt.ist(d) for d in tage_bereich(von, bis))
            h_norm = sum(hgt.norm(d) for d in tage_bereich(von, bis))
        return modell.bereinigen(kwh, h_ist, h_norm) / tage

    # --- Abgeschlossene Perioden: Abrechnungen + Jahre ohne Abrechnung aus Ablesungen
    perioden: list[dict] = []
    for a in abrechnungen:
        perioden.append(
            {
                "von": a.von.isoformat(),
                "bis": a.bis.isoformat(),
                "quelle": "abrechnung",
                "id": a.id,
                "kwh": a.verbrauch_kwh,
                "tage": a.tage,
                "abgedeckt_tage": a.tage,
                "vollstaendig": True,
                "kwh_pro_tag": _r(a.kwh_pro_tag),
                "bereinigt_kwh_pro_tag": _r(
                    bereinigt_pro_tag(a.von, a.bis, a.verbrauch_kwh, a.tage, gemessen=False)
                ),
                "kosten_brutto": a.kosten_brutto,
            }
        )

    erste = lokales_datum(min(a.zeitpunkt for a in ablesungen), tz) if ablesungen else None
    laufend = b.laufende_periode(abrechnungen, erste, heute)
    if laufend:
        for von, bis in b.offene_perioden(abrechnungen, erste, laufend[0]):
            s = b.periodensumme(reihe, von, bis)
            if s.abgedeckt_tage <= 0:
                continue
            perioden.append(
                {
                    "von": von.isoformat(),
                    "bis": bis.isoformat(),
                    "quelle": "ablesungen",
                    "id": None,
                    "kwh": _r(s.kwh, 1),
                    "tage": s.tage,
                    "abgedeckt_tage": _r(s.abgedeckt_tage, 1),
                    "vollstaendig": s.abdeckung >= 0.98,
                    "kwh_pro_tag": _r(s.kwh_pro_tag),
                    "bereinigt_kwh_pro_tag": _r(
                        bereinigt_pro_tag(von, bis, s.kwh, s.abgedeckt_tage, gemessen=True)
                    ),
                    "kosten_brutto": None,
                }
            )
            if abrechnungen:
                hinweise.append(
                    f"Abrechnung {von:%d.%m.%Y}–{bis:%d.%m.%Y} fehlt – Werte aus Ablesungen"
                    f" ({s.abdeckung:.0%} abgedeckt). Abrechnung unter „Verwaltung“ erfassen."
                )

    # --- Laufende Periode, Prognose, Vergleichswert
    laufend_json = vorjahr_json = prog = None
    if laufend:
        von, bis = laufend
        bis_heute = min(bis, heute)
        s = b.periodensumme(reihe, von, bis_heute)

        tageswert, methode = _tageswert_funktion(medium, modell, hgt, s, reihe, heute, abrechnungen)
        if tageswert:
            prog = prognose(reihe, von, bis, tageswert, tarife, methode)

        # Ø/Tag aufs ganze Abrechnungsjahr – bei Gas bei Normalwetter, damit Teil-
        # zeiträume mit ganzen Jahren vergleichbar sind (Fehler der Version 1).
        vergleich_pro_tag = None
        if s.abgedeckt_tage >= MIN_TAGE_FUER_VERGLEICH:
            if modell:
                gem = b.periodensumme(reihe, von, bis)
                h_ist = b.gewichtete_summe(reihe, von, bis, hgt.ist)
                h_norm = b.gewichtete_summe(reihe, von, bis, hgt.norm)
                rest = sum(
                    (1 - (reihe[d].abdeckung if d in reihe else 0)) * modell.tageswert(hgt.norm(d))
                    for d in tage_bereich(von, bis)
                )
                vergleich_pro_tag = (modell.bereinigen(gem.kwh, h_ist, h_norm) + rest) / gem.tage
            elif prog:
                vergleich_pro_tag = prog.gesamt_kwh / prog.tage
        else:
            hinweise.append(
                f"Laufende Periode: erst {s.abgedeckt_tage:.0f} Tage durch Ablesungen belegt"
                f" – Vergleich ab {MIN_TAGE_FUER_VERGLEICH} Tagen."
            )

        laufend_json = {
            "von": von.isoformat(),
            "bis": bis.isoformat(),
            "tage": (bis - von).days + 1,
            "tage_vergangen": (bis_heute - von).days + 1,
            "kwh": _r(s.kwh, 1),
            "abgedeckt_tage": _r(s.abgedeckt_tage, 1),
            "kwh_pro_tag": _r(s.kwh_pro_tag),
            "vergleich_kwh_pro_tag": _r(vergleich_pro_tag),
            "vergleich_methode": "normalwetter" if modell else "hochgerechnet",
        }

        # Gleicher Zeitraum im Vorjahr – nur wenn beide Zeiträume gut belegt sind
        v_von, v_bis = add_jahre(von, -1), add_jahre(bis_heute, -1)
        sv = b.periodensumme(reihe, v_von, v_bis)
        if (
            s.abdeckung >= 0.9
            and sv.abdeckung >= 0.9
            and s.abgedeckt_tage >= MIN_TAGE_FUER_VERGLEICH
        ):
            akt_b = bereinigt_pro_tag(von, bis_heute, s.kwh, s.abgedeckt_tage, gemessen=True)
            vj_b = bereinigt_pro_tag(v_von, v_bis, sv.kwh, sv.abgedeckt_tage, gemessen=True)
            vorjahr_json = {
                "von": v_von.isoformat(),
                "bis": v_bis.isoformat(),
                "kwh_pro_tag": _r(sv.kwh_pro_tag),
                "aktuell_kwh_pro_tag": _r(s.kwh_pro_tag),
                "differenz_prozent": _r(b.prozent_differenz(s.kwh_pro_tag, sv.kwh_pro_tag), 1),
                "bereinigt_kwh_pro_tag": _r(vj_b),
                "aktuell_bereinigt_kwh_pro_tag": _r(akt_b),
                "bereinigt_differenz_prozent": _r(b.prozent_differenz(akt_b, vj_b), 1),
            }

    # --- Vergleich mit letzter Periode und Langzeit-Schnitt
    schluessel = "bereinigt_kwh_pro_tag" if modell else "kwh_pro_tag"
    referenzen = [p for p in perioden if p["vollstaendig"] and p[schluessel] is not None]
    aktuell = laufend_json["vergleich_kwh_pro_tag"] if laufend_json else None
    vergleich = {
        "basis": "normalwetter" if modell else "roh",
        "letzte_periode": None,
        "langzeit": None,
    }
    if referenzen:
        letzte = referenzen[-1]
        vergleich["letzte_periode"] = {
            "von": letzte["von"],
            "bis": letzte["bis"],
            "kwh_pro_tag": letzte[schluessel],
            "differenz_prozent": _r(b.prozent_differenz(aktuell, letzte[schluessel]), 1),
        }
        langzeit = b.gewichteter_schnitt(
            (p[schluessel] * p["abgedeckt_tage"], p["abgedeckt_tage"]) for p in referenzen
        )
        vergleich["langzeit"] = {
            "kwh_pro_tag": _r(langzeit),
            "anzahl": len(referenzen),
            "differenz_prozent": _r(b.prozent_differenz(aktuell, langzeit), 1),
        }

    # --- Zeitreihe für das Diagramm
    reihe_json = []
    hgt_summen = (
        b.summe_nach({d: hgt.tage[d] for d in reihe if d in hgt.tage}, aufloesung)
        if medium == "gas" and hgt.tage
        else {}
    )
    for eintrag in b.aggregiere(reihe, aufloesung):
        eintrag["kwh"] = _r(eintrag["kwh"])
        eintrag["abgedeckt_tage"] = _r(eintrag["abgedeckt_tage"], 2)
        if hgt_summen:
            eintrag["hgt"] = _r(hgt_summen.get(eintrag["von"]), 1)
        reihe_json.append(eintrag)

    letzte_ablesung = max(ablesungen, key=lambda a: a.zeitpunkt) if ablesungen else None
    return {
        "medium": medium,
        "einheit": EINHEIT[medium],
        "letzte_ablesung": {
            "zeitpunkt": iso_lokal(letzte_ablesung.zeitpunkt, tz),
            "stand": letzte_ablesung.stand,
            "alter_tage": _r((e.jetzt - letzte_ablesung.zeitpunkt).total_seconds() / 86400, 1),
        }
        if letzte_ablesung
        else None,
        "typisch_kwh_pro_tag": _r(b.median_kwh_pro_tag(ivs)),
        "reihe": reihe_json,
        "laufend": laufend_json,
        "vorjahr": vorjahr_json,
        "perioden": perioden,
        "vergleich": vergleich,
        "prognose": _prognose_json(prog),
        "modell": {
            "grundlast_kwh_tag": _r(modell.grundlast),
            "kwh_je_hgt": _r(modell.je_hgt, 3),
            "r2": _r(modell.r2, 3),
            "beobachtungen": modell.n,
            "aus_ablesungen": sum(1 for x in beobachtungen if x.quelle == "ablesung"),
            "aus_abrechnungen": sum(1 for x in beobachtungen if x.quelle == "abrechnung"),
            "status": modell.status,
        }
        if modell
        else None,
        "hinweise": hinweise,
    }


def _konstant(rate: float) -> Callable[[date], float]:
    return lambda _d: rate


def _tageswert_funktion(
    medium: str,
    modell: gm.GasModell | None,
    hgt: gm.Hgt,
    laufend: b.PeriodenSumme,
    reihe: dict[date, b.TagesWert],
    heute: date,
    abrechnungen: list[Abrechnung],
) -> tuple[Callable[[date], float] | None, str]:
    """Womit werden nicht belegte Tage geschätzt?"""
    if medium == "gas" and modell:
        return (lambda d: modell.tageswert(hgt.ist(d))), "hgt-modell"
    # Durchschnitt: laufende Periode → letzte 365 Tage → letzte Abrechnung
    kandidaten = [laufend, b.periodensumme(reihe, add_jahre(heute, -1), heute)]
    for s in kandidaten:
        if s.abgedeckt_tage >= MIN_TAGE_FUER_VERGLEICH and s.kwh_pro_tag is not None:
            return _konstant(s.kwh_pro_tag), "durchschnitt"
    if abrechnungen:
        return _konstant(abrechnungen[-1].kwh_pro_tag), "durchschnitt"
    return None, "durchschnitt"


def auswerten(e: Eingangsdaten, aufloesung: str = "monat") -> dict:
    hgt = _hgt_quelle(e)
    return {
        "stand": iso_lokal(e.jetzt, e.tz),
        "aufloesung": aufloesung,
        "medien": {m: medium_auswerten(m, e, hgt, aufloesung) for m in MEDIEN},
        "wetter": {
            "verfuegbar": hgt.verfuegbar,
            "tage": len(hgt.tage),
            "letzter_tag": max(hgt.tage).isoformat() if hgt.tage else None,
            "hgt_innen": e.hgt_parameter.innen,
            "hgt_heizgrenze": e.hgt_parameter.heizgrenze,
        },
    }


def tabellen(e: Eingangsdaten) -> dict[str, list[dict]]:
    """Ablesungstabellen je Medium."""
    ergebnis = {}
    for medium in MEDIEN:
        ablesungen = [a for a in e.ablesungen if a.medium == medium]
        ivs = b.intervalle(ablesungen, b.faktor_funktion(medium, e.tarife, e.tz))
        ergebnis[medium] = ablesungstabelle(ablesungen, ivs, e.tz)
    return ergebnis
