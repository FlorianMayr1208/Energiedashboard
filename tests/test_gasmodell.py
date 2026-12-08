from __future__ import annotations

from datetime import date, timedelta

import pytest

from energie import berechnung as b
from energie import gasmodell as gm
from energie.modelle import Abrechnung
from energie.zeit import tage_bereich
from tests.conftest import ablesung, synthetische_temperaturen

P = gm.HgtParameter()


def test_heizgradtage_oesterreichische_definition():
    assert gm.hgt(5.0, P) == 15.0
    assert gm.hgt(11.9, P) == pytest.approx(8.1)
    assert gm.hgt(12.0, P) == 0.0  # Heizgrenze: nur Tage *unter* 12 °C
    assert gm.hgt(18.0, P) == 0.0


def test_klima_braucht_ganzes_jahr_und_glaettet():
    halb = gm.hgt_reihe(synthetische_temperaturen(date(2024, 1, 1), date(2024, 6, 30)), P)
    assert gm.klima(halb) == {}
    voll = gm.hgt_reihe(synthetische_temperaturen(date(2015, 1, 1), date(2024, 12, 31)), P)
    k = gm.klima(voll)
    assert len(k) == 365
    assert k[(1, 15)] > 15 and k[(7, 15)] < 1
    quelle = gm.Hgt(voll, k)
    assert quelle.norm(date(2024, 2, 29)) == k[(2, 28)]


def _gasdaten(a: float, b_: float, von: date, bis: date, schritt: int = 7):
    """Wöchentliche Ablesungen eines Haushalts, der exakt dem Modell folgt."""
    temps = synthetische_temperaturen(von - timedelta(days=1), bis + timedelta(days=schritt))
    hgt = gm.hgt_reihe(temps, P)
    stand, abl, d = 1000.0, [], von
    while d <= bis:
        abl.append(ablesung("gas", f"{d} 00:00", stand))
        for t in tage_bereich(d, d + timedelta(days=schritt - 1)):
            stand += a + b_ * hgt[t]  # Faktor 1 → kWh = m³
        d += timedelta(days=schritt)
    return abl, temps, hgt


def test_regression_findet_grundlast_und_heizanteil():
    abl, _temps, hgt = _gasdaten(8.0, 3.5, date(2023, 1, 2), date(2025, 12, 29))
    ivs = b.intervalle(abl, lambda _t: 1.0)
    quelle = gm.Hgt(hgt, gm.klima(hgt))
    beob = gm.beobachtungen_aus_intervallen(ivs, quelle, ivs[0].start)
    modell = gm.schaetze_modell(beob)
    assert modell.status == "ok"
    assert modell.grundlast == pytest.approx(8.0, rel=1e-3)
    assert modell.je_hgt == pytest.approx(3.5, rel=1e-3)
    assert modell.r2 == pytest.approx(1.0, abs=1e-6)


def test_wenige_beobachtungen_ergeben_vorlaeufiges_modell():
    beob = [
        gm.Beobachtung(365, 3000, 9000, "abrechnung"),
        gm.Beobachtung(365, 3300, 9800, "abrechnung"),
    ]
    modell = gm.schaetze_modell(beob)
    assert modell.status == "vorlaeufig" and modell.grundlast == 0
    assert modell.je_hgt == pytest.approx((3000 * 9000 + 3300 * 9800) / (3000**2 + 3300**2))


def test_ohne_heiztage_kein_modell():
    assert gm.schaetze_modell([gm.Beobachtung(30, 0, 240, "ablesung")] * 5) is None
    assert gm.schaetze_modell([]) is None


def test_negative_grundlast_wird_auf_null_gesetzt():
    beob = [gm.Beobachtung(10, h, 3.0 * h - 5 * 10, "ablesung") for h in (50, 80, 120, 160, 200)]
    modell = gm.schaetze_modell(beob)
    assert modell.grundlast == 0 and modell.je_hgt > 0


def test_bereinigung():
    modell = gm.GasModell(grundlast=8, je_hgt=3.5, r2=None, n=10, status="ok")
    # kalter Winter: 300 HGT mehr als normal → 1050 kWh weniger nach Bereinigung
    assert modell.bereinigen(10000, 3300, 3000) == pytest.approx(10000 - 1050)


def test_abrechnung_nur_wenn_nicht_durch_ablesungen_belegt():
    hgt = gm.hgt_reihe(synthetische_temperaturen(date(2020, 1, 1), date(2025, 12, 31)), P)
    quelle = gm.Hgt(hgt, gm.klima(hgt))
    abr = [Abrechnung("gas", date(2023, 3, 1), date(2024, 2, 29), 9000)]
    leer = gm.beobachtungen_aus_abrechnungen(abr, quelle, date(2022, 1, 1), {})
    assert len(leer) == 1 and leer[0].tage == 366
    belegt = {d: b.TagesWert(25, 1.0) for d in tage_bereich(date(2023, 3, 1), date(2024, 2, 29))}
    assert gm.beobachtungen_aus_abrechnungen(abr, quelle, date(2022, 1, 1), belegt) == []
