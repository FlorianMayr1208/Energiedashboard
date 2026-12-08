from __future__ import annotations

from datetime import date, timedelta

import pytest

from energie import gasmodell as gm
from energie.auswertung import Eingangsdaten, auswerten
from energie.legacy import HISTORISCHE_ABRECHNUNGEN
from energie.modelle import Tarif
from energie.zeit import tage_bereich
from tests.conftest import ablesung, lokal, synthetische_temperaturen

P = gm.HgtParameter()
FAKTOR_1 = Tarif("gas", date(2000, 1, 1), brennwert=10.0, zustandszahl=1.0)  # 1 m³ = 10 kWh
JETZT = lokal("2026-08-15 12:00")  # Sommer, mitten in der laufenden Periode


def _haushalt(a=8.0, b_=3.5, strom_tag=4.0):
    """Wöchentliche Ablesungen ab 06.03.2023 eines Haushalts mit konstantem Verhalten."""
    temps = synthetische_temperaturen(date(2006, 1, 1), date(2026, 8, 20))
    hgt = gm.hgt_reihe(temps, P)
    abl, gas, strom, d = [], 500.0, 20000.0, date(2023, 3, 6)
    while d <= date(2026, 8, 10):
        abl += [
            ablesung("gas", f"{d} 07:00", round(gas, 4)),
            ablesung("strom", f"{d} 07:00", strom),
        ]
        for t in tage_bereich(d, d + timedelta(days=6)):
            gas += (a + b_ * hgt[t]) / 10
            strom += strom_tag
        d += timedelta(days=7)
    # Wetter liegt bis gestern vor
    return abl, {t: v for t, v in temps.items() if t <= date(2026, 8, 14)}


def test_gasvergleich_ist_saisonbereinigt():
    """Version 1: Sommer-Teilzeitraum vs. Ganzjahresschnitt ergab scheinbar riesige Einsparungen."""
    abl, temps = _haushalt()
    e = Eingangsdaten(abl, [], [FAKTOR_1], temps, P, JETZT)
    gas = auswerten(e)["medien"]["gas"]

    assert gas["modell"]["status"] == "ok"
    assert gas["modell"]["grundlast_kwh_tag"] == pytest.approx(8.0, rel=0.02)
    assert gas["modell"]["kwh_je_hgt"] == pytest.approx(3.5, rel=0.02)
    assert gas["laufend"]["von"] == "2026-03-06"
    assert [p["quelle"] for p in gas["perioden"]] == ["ablesungen"] * 3

    vergleich = gas["vergleich"]
    assert vergleich["basis"] == "normalwetter"
    assert abs(vergleich["letzte_periode"]["differenz_prozent"]) < 1.5
    assert abs(vergleich["langzeit"]["differenz_prozent"]) < 1.5

    # Der naive Vergleich der Version 1 wäre stark verzerrt:
    roh_aktuell = gas["laufend"]["kwh_pro_tag"]
    roh_vorjahr = gas["perioden"][-1]["kwh_pro_tag"]
    assert (roh_aktuell - roh_vorjahr) / roh_vorjahr * 100 < -25


def test_ohne_wetter_bleibt_gasvergleich_roh_mit_hinweis():
    abl, _temps = _haushalt()
    gas = auswerten(Eingangsdaten(abl, [], [FAKTOR_1], {}, P, JETZT))["medien"]["gas"]
    assert gas["modell"] is None
    assert gas["vergleich"]["basis"] == "roh"
    assert any("Keine Wetterdaten" in h for h in gas["hinweise"])


def test_strom_prognose_kosten_und_vorjahr():
    abl, temps = _haushalt()
    tarife = [
        FAKTOR_1,
        Tarif(
            "strom",
            date(2025, 1, 1),
            arbeitspreis_ct_kwh=25,
            grundpreis_eur_jahr=60,
            teilbetrag_eur_monat=40,
        ),
    ]
    strom = auswerten(Eingangsdaten(abl, [], tarife, temps, P, JETZT))["medien"]["strom"]
    assert strom["laufend"]["kwh_pro_tag"] == pytest.approx(4.0, abs=1e-6)
    assert strom["vergleich"]["letzte_periode"]["differenz_prozent"] == pytest.approx(0, abs=0.01)
    assert strom["vorjahr"]["differenz_prozent"] == pytest.approx(0, abs=0.01)

    p = strom["prognose"]
    assert p["tage"] == 365 and p["gesamt_kwh"] == pytest.approx(1460, abs=1)
    assert p["kosten_eur"] == pytest.approx(1460 * 0.25 + 60, abs=0.5)
    assert p["saldo_eur"] == pytest.approx(1460 * 0.25 + 60 - 480, abs=0.5)
    assert strom["letzte_ablesung"]["alter_tage"] == pytest.approx(5.2, abs=0.1)


def test_alte_abrechnungen_und_fehlende_abrechnung():
    abl, temps = _haushalt()
    e = Eingangsdaten(abl, list(HISTORISCHE_ABRECHNUNGEN), [FAKTOR_1], temps, P, JETZT)
    strom = auswerten(e)["medien"]["strom"]
    quellen = [(p["von"], p["quelle"]) for p in strom["perioden"]]
    assert quellen == [
        ("2022-03-23", "abrechnung"),
        ("2023-03-07", "abrechnung"),
        ("2024-03-18", "abrechnung"),
        ("2025-03-18", "ablesungen"),
    ]
    assert strom["laufend"]["von"] == "2026-03-18"
    assert any("2025–17.03.2026 fehlt" in h for h in strom["hinweise"])
    gas = auswerten(e)["medien"]["gas"]
    assert all(p["bereinigt_kwh_pro_tag"] is not None for p in gas["perioden"])


@pytest.mark.parametrize("aufloesung", ["tag", "woche", "monat"])
def test_reihe_summe_bleibt_gleich(aufloesung):
    abl, temps = _haushalt()
    e = Eingangsdaten(abl, [], [FAKTOR_1], temps, P, JETZT)
    reihe = auswerten(e, aufloesung)["medien"]["strom"]["reihe"]
    tage = (lokal("2026-08-10 07:00") - lokal("2023-03-06 07:00")).total_seconds() / 86400
    assert sum(r["kwh"] for r in reihe) == pytest.approx(4.0 * round(tage), abs=1)
    assert "hgt" in auswerten(e, aufloesung)["medien"]["gas"]["reihe"][0]


def test_leere_datenbank():
    ergebnis = auswerten(Eingangsdaten([], [], [], {}, P, JETZT))
    for m in ("strom", "gas"):
        assert ergebnis["medien"][m]["laufend"] is None
        assert ergebnis["medien"][m]["reihe"] == []
        assert ergebnis["medien"][m]["prognose"] is None


def test_abrechnungen_nur_solange_ablesungen_kein_jahr_abdecken():
    abl, temps = _haushalt()
    abr = [a for a in HISTORISCHE_ABRECHNUNGEN if a.medium == "gas"]
    voll = auswerten(Eingangsdaten(abl, abr, [FAKTOR_1], temps, P, JETZT))["medien"]["gas"]
    assert voll["modell"]["aus_abrechnungen"] == 0

    kurz = [a for a in abl if a.zeitpunkt >= lokal("2026-03-01 00:00")]  # nur ~5 Monate
    wenig = auswerten(Eingangsdaten(kurz, abr, [FAKTOR_1], temps, P, JETZT))["medien"]["gas"]
    assert wenig["modell"]["aus_abrechnungen"] == 2
