from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from energie import berechnung as b
from energie.legacy import HISTORISCHE_ABRECHNUNGEN
from energie.modelle import STANDARD_BRENNWERT, STANDARD_ZUSTANDSZAHL, Tarif
from energie.validierung import parse_zahl_text
from tests.conftest import ablesung, lokal

EINS = lambda _t: 1.0  # noqa: E731


def test_tage_werden_nicht_abgeschnitten():
    """Version 1 nutzte timedelta.days: 1 Tag 23 h → 1 Tag."""
    ivs = b.intervalle(
        [ablesung("strom", "2025-01-01 00:00", 100), ablesung("strom", "2025-01-02 23:00", 139.2)],
        EINS,
    )
    assert ivs[0].tage == pytest.approx(47 / 24)
    assert ivs[0].kwh_pro_tag == pytest.approx(39.2 / (47 / 24))


def test_zaehlertausch_ohne_und_mit_endstand():
    basis = [
        ablesung("strom", "2025-01-01 00:00", 9000),
        ablesung("strom", "2025-01-11 00:00", 9100),
    ]
    ohne = [*basis, ablesung("strom", "2025-01-21 00:00", 5, neuer_zaehler=True)]
    mit = [*basis, ablesung("strom", "2025-01-21 00:00", 5, neuer_zaehler=True, endstand_alt=9180)]
    weiter = [ablesung("strom", "2025-01-31 00:00", 105)]

    ivs_ohne = b.intervalle(ohne + weiter, EINS)
    assert [iv.menge for iv in ivs_ohne] == [100, 100]  # Lücke statt negativem Verbrauch

    ivs_mit = b.intervalle(mit + weiter, EINS)
    assert [iv.menge for iv in ivs_mit] == [100, 80, 100]


def test_tagesreihe_verteilt_teiltage_anteilig():
    ivs = b.intervalle(
        [ablesung("strom", "2025-01-01 12:00", 0), ablesung("strom", "2025-01-03 12:00", 48)], EINS
    )
    reihe = b.tagesreihe(ivs)
    assert [round(w.kwh, 6) for w in reihe.values()] == [12, 24, 12]
    assert [round(w.abdeckung, 6) for w in reihe.values()] == [0.5, 1, 0.5]


def test_tagesreihe_sommerzeitumstellung():
    """30.03.2025 hat in Wien nur 23 Stunden."""
    ivs = b.intervalle(
        [ablesung("strom", "2025-03-29 00:00", 0), ablesung("strom", "2025-03-31 00:00", 47)], EINS
    )
    reihe = b.tagesreihe(ivs)
    assert reihe[date(2025, 3, 29)].kwh == pytest.approx(24)
    assert reihe[date(2025, 3, 30)].kwh == pytest.approx(23)
    assert reihe[date(2025, 3, 30)].abdeckung == pytest.approx(1)


def test_tagesreihe_erhaelt_summe():
    rng = random.Random(42)
    t, stand, abl = lokal("2024-01-01 08:00"), 1000.0, []
    for _ in range(80):
        abl.append(ablesung("strom", t.strftime("%Y-%m-%d %H:%M"), stand))
        t += timedelta(hours=rng.uniform(5, 24 * 20))
        stand += rng.uniform(0, 100)
    ivs = b.intervalle(abl, EINS)
    reihe = b.tagesreihe(ivs)
    assert sum(w.kwh for w in reihe.values()) == pytest.approx(sum(iv.kwh for iv in ivs))
    assert all(0 <= w.abdeckung <= 1 for w in reihe.values())


def test_aggregation_markiert_unvollstaendige_monate():
    ivs = b.intervalle(
        [ablesung("strom", "2025-01-15 00:00", 0), ablesung("strom", "2025-03-01 00:00", 450)], EINS
    )
    monate = b.aggregiere(b.tagesreihe(ivs), "monat")
    assert [m["von"] for m in monate] == ["2025-01-01", "2025-02-01"]
    assert monate[0]["vollstaendig"] is False and monate[1]["vollstaendig"] is True
    assert monate[0]["kwh"] == pytest.approx(170) and monate[1]["kwh"] == pytest.approx(280)
    wochen = b.aggregiere(b.tagesreihe(ivs), "woche")
    assert date.fromisoformat(wochen[0]["von"]).weekday() == 0


def test_gas_faktor_nach_gueltigkeit():
    tarife = [
        Tarif("gas", date(2024, 1, 1), brennwert=11.0, zustandszahl=0.9),
        Tarif("gas", date(2025, 1, 1), brennwert=11.5, zustandszahl=0.95),
        Tarif("gas", date(2025, 6, 1), arbeitspreis_ct_kwh=10),  # nur Preis, kein Faktor
    ]
    f = b.gas_faktor_funktion(tarife)
    assert f(lokal("2023-06-01 12:00")) == pytest.approx(9.9)  # vor dem ersten: erster
    assert f(lokal("2024-12-31 12:00")) == pytest.approx(9.9)
    assert f(lokal("2025-07-01 12:00")) == pytest.approx(10.925)
    standard = b.gas_faktor_funktion([])
    assert standard(lokal("2025-01-01 00:00")) == pytest.approx(
        STANDARD_BRENNWERT * STANDARD_ZUSTANDSZAHL
    )


def test_gewichteter_langzeitschnitt_der_alten_abrechnungen():
    for medium, erwartet in (("strom", 4.2035), ("gas", 23.0483)):
        abr = [a for a in HISTORISCHE_ABRECHNUNGEN if a.medium == medium]
        assert b.gewichteter_schnitt((a.verbrauch_kwh, a.tage) for a in abr) == pytest.approx(
            erwartet, abs=1e-4
        )
    # Abrechnungstage inklusive Start- und Endtag wie in Version 1 (349/377/365)
    assert [a.tage for a in HISTORISCHE_ABRECHNUNGEN[:3]] == [349, 377, 365]


def test_laufende_periode_rollt_ueber_fehlende_abrechnungen():
    abr = [a for a in HISTORISCHE_ABRECHNUNGEN if a.medium == "strom"]
    laufend = b.laufende_periode(abr, None, date(2026, 12, 8))
    assert laufend == (date(2026, 3, 18), date(2027, 3, 17))
    assert b.offene_perioden(abr, None, laufend[0]) == [(date(2025, 3, 18), date(2026, 3, 17))]
    assert b.laufende_periode([], date(2026, 5, 1), date(2026, 12, 8)) == (
        date(2026, 5, 1),
        date(2027, 4, 30),
    )
    assert b.laufende_periode([], None, date(2026, 12, 8)) is None
    assert b.offene_perioden([], date(2025, 5, 1), date(2026, 5, 1)) == [
        (date(2025, 5, 1), date(2026, 4, 30))
    ]


class TestPlausibilitaet:
    bestehende = (
        ablesung("strom", "2025-01-01 08:00", 1000),
        ablesung("strom", "2025-01-08 08:00", 1030),
        ablesung("strom", "2025-01-15 08:00", 1060),
        ablesung("strom", "2025-01-29 08:00", 1120),
    )
    jetzt = lokal("2025-03-01 12:00")

    def pruefe(self, neu):
        return b.pruefe_ablesung(neu, list(self.bestehende), EINS, self.jetzt)

    def test_ok(self):
        p = self.pruefe(ablesung("strom", "2025-02-05 08:00", 1150))
        assert p.fehler == [] and p.warnungen == []

    def test_kleiner_als_vorher(self):
        p = self.pruefe(ablesung("strom", "2025-02-05 08:00", 1110))
        assert "kleiner als die vorherige Ablesung" in p.fehler[0]

    def test_zaehlertausch_erlaubt_kleineren_stand(self):
        p = self.pruefe(
            ablesung("strom", "2025-02-05 08:00", 3, neuer_zaehler=True, endstand_alt=1150)
        )
        assert p.fehler == []

    def test_groesser_als_nachher(self):
        p = self.pruefe(ablesung("strom", "2025-01-10 08:00", 1070))
        assert "größer als die nachfolgende" in p.fehler[0]

    def test_zukunft_und_duplikat(self):
        assert self.pruefe(ablesung("strom", "2025-03-02 12:00", 1200)).fehler
        assert (
            "bereits eine Ablesung"
            in self.pruefe(ablesung("strom", "2025-01-29 08:00", 1120)).fehler[0]
        )

    def test_ausreisser_warnung(self):
        p = self.pruefe(ablesung("strom", "2025-02-05 08:00", 1220))  # 14 kWh/Tag statt ~4
        assert p.fehler == [] and "mehr als dreimal" in p.warnungen[0]


@pytest.mark.parametrize(
    ("text", "wert"),
    [
        ("12345,67", 12345.67),
        ("12.345,67", 12345.67),
        ("12345.67", 12345.67),
        ("12,345.67", 12345.67),
        ("1.234.567", 1234567),
        (" 12 345,6 ", 12345.6),
        ("42", 42),
    ],
)
def test_zahlen_eingabe(text, wert):
    assert parse_zahl_text(text) == pytest.approx(wert)


@pytest.mark.parametrize("text", ["abc", "12,3,4.5x", "", "1e5"])
def test_zahlen_eingabe_ungueltig(text):
    with pytest.raises(ValueError):
        parse_zahl_text(text)
