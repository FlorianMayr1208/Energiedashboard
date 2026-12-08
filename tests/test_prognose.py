from __future__ import annotations

from datetime import date

import pytest

from energie.berechnung import TagesWert
from energie.modelle import Tarif
from energie.prognose import prognose, tarif_am
from energie.zeit import tage_bereich

VON, BIS = date(2025, 3, 1), date(2026, 2, 28)  # 365 Tage


def _halb_gemessen():
    """Erste 100 Tage gemessen mit 4 kWh/Tag, dazu ein halb belegter Tag."""
    reihe = {d: TagesWert(4.0, 1.0) for d in list(tage_bereich(VON, BIS))[:100]}
    reihe[date(2025, 6, 9)] = TagesWert(2.0, 0.5)
    return reihe


def test_hochrechnung_fuellt_nur_unbelegte_tagesanteile():
    p = prognose(_halb_gemessen(), VON, BIS, lambda _d: 5.0, [], "durchschnitt")
    assert p.tage == 365
    assert p.gemessen_kwh == pytest.approx(402)
    assert p.abgedeckt_tage == pytest.approx(100.5)
    assert p.geschaetzt_kwh == pytest.approx(264.5 * 5)
    assert p.kosten_eur is None and "Kein Tarif" in p.hinweise[0]


def test_kosten_mit_tarifwechsel_und_saldo():
    tarife = [
        Tarif(
            "strom",
            date(2024, 1, 1),
            arbeitspreis_ct_kwh=30,
            grundpreis_eur_jahr=73,
            teilbetrag_eur_monat=40,
        ),
        Tarif(
            "strom",
            date(2025, 9, 1),
            arbeitspreis_ct_kwh=20,
            grundpreis_eur_jahr=73,
            teilbetrag_eur_monat=40,
        ),
    ]
    p = prognose({}, VON, BIS, lambda _d: 4.0, tarife, "durchschnitt")
    vor = (date(2025, 9, 1) - VON).days  # 184 Tage zum alten Preis
    nach = 365 - vor
    assert p.kosten_eur == pytest.approx(vor * 4 * 0.30 + nach * 4 * 0.20 + 73)
    assert p.teilbetraege_eur == pytest.approx(480)
    assert p.saldo_eur == pytest.approx(p.kosten_eur - 480)


def test_fehlender_teilbetrag_kein_saldo():
    tarife = [Tarif("gas", date(2024, 1, 1), arbeitspreis_ct_kwh=10)]
    p = prognose({}, VON, BIS, lambda _d: 20.0, tarife, "hgt-modell")
    assert p.kosten_eur == pytest.approx(730)
    assert p.saldo_eur is None and "Teilbetrag fehlt" in p.hinweise[0]


def test_tarif_am():
    tarife = [
        Tarif("gas", date(2024, 1, 1), arbeitspreis_ct_kwh=9),
        Tarif("gas", date(2025, 1, 1), arbeitspreis_ct_kwh=11),
    ]
    assert tarif_am(tarife, date(2023, 1, 1)).arbeitspreis_ct_kwh == 9
    assert tarif_am(tarife, date(2025, 1, 1)).arbeitspreis_ct_kwh == 11
    assert tarif_am([], date(2025, 1, 1)) is None
