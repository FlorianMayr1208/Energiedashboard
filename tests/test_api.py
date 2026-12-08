from __future__ import annotations

from datetime import date

import pytest

from energie import repo, wetter
from energie.db import verbinden


def _post(client, **daten):
    return client.post("/api/ablesungen", json=daten)


def test_ablesung_mit_deutschem_zahlenformat(client):
    r = _post(client, zeitpunkt="2025-01-01T08:00", strom="12.345,67", gas="1.234,5")
    assert r.status_code == 201
    tabellen = client.get("/api/ablesungen").get_json()
    assert tabellen["strom"][0]["stand"] == 12345.67
    assert tabellen["gas"][0]["stand"] == 1234.5
    assert tabellen["strom"][0]["zeitpunkt"] == "2025-01-01T08:00:00+01:00"


def test_ungueltige_eingaben_geben_400_statt_500(client):
    assert _post(client).status_code == 400
    r = _post(client, strom="zwölf")
    assert r.status_code == 400 and "keine gültige Zahl" in r.get_json()["fehler"][0]
    assert _post(client, strom="1", zeitpunkt="gestern").status_code == 400
    assert client.post("/api/ablesungen", data="kein json").status_code == 400


def test_rueckwaerts_ausreisser_und_bestaetigung(client):
    for tag, stand in (("01", 1000), ("08", 1030), ("15", 1060)):
        assert _post(client, zeitpunkt=f"2025-01-{tag}T08:00", strom=stand).status_code == 201

    r = _post(client, zeitpunkt="2025-01-22T08:00", strom="1050")
    assert r.status_code == 400 and "kleiner als die vorherige" in r.get_json()["fehler"][0]

    r = _post(client, zeitpunkt="2025-01-22T08:00", strom="1200")
    assert r.status_code == 409 and r.get_json()["bestaetigung_noetig"]

    r = _post(client, zeitpunkt="2025-01-22T08:00", strom="1200", bestaetigt=True)
    assert r.status_code == 201
    gespeichert = r.get_json()["gespeichert"][0]
    assert gespeichert["kwh"] == 140 and gespeichert["tage"] == 7


def test_zaehlertausch(client):
    _post(client, zeitpunkt="2025-01-01T08:00", strom=9000)
    r = _post(
        client,
        zeitpunkt="2025-01-11T08:00",
        strom={"stand": "3", "neuer_zaehler": True, "endstand_alt": "9040"},
    )
    assert r.status_code == 201
    assert r.get_json()["gespeichert"][0]["kwh"] == 40
    r = _post(client, zeitpunkt="2025-01-21T08:00", strom=43)
    assert r.get_json()["gespeichert"][0]["kwh"] == 40


def test_bearbeiten_und_loeschen_per_id(client):
    _post(client, zeitpunkt="2025-01-01T08:00", strom=100, gas=50)
    _post(client, zeitpunkt="2025-01-08T08:00", strom=128)
    strom = client.get("/api/ablesungen").get_json()["strom"]
    neueste = strom[0]["id"]

    r = client.put(f"/api/ablesungen/{neueste}", json={"stand": "135", "notiz": "korrigiert"})
    assert r.status_code == 200 and r.get_json()["gespeichert"]["kwh"] == 35

    r = client.put(f"/api/ablesungen/{neueste}", json={"stand": "50"})
    assert r.status_code == 400

    assert client.delete(f"/api/ablesungen/{neueste}").status_code == 200
    assert client.delete(f"/api/ablesungen/{neueste}").status_code == 404
    rest = client.get("/api/ablesungen").get_json()
    assert len(rest["strom"]) == 1 and len(rest["gas"]) == 1


def test_eingabe_info(client):
    info = client.get("/api/eingabe-info").get_json()
    assert info["strom"]["letzte"] is None
    _post(client, zeitpunkt="2025-01-01T08:00", strom=100)
    info = client.get("/api/eingabe-info").get_json()
    assert info["strom"]["letzte"]["stand"] == 100
    assert info["gas"]["faktor"] == pytest.approx(11.493 * 0.947)


def test_abrechnungen_crud_und_ueberschneidung(client):
    neu = {"medium": "strom", "von": "2024-03-18", "bis": "2025-03-17", "verbrauch_kwh": "1.591,01"}
    r = client.post("/api/abrechnungen", json=neu)
    assert r.status_code == 201
    a = r.get_json()
    assert a["tage"] == 365 and a["kwh_pro_tag"] == 4.36

    r = client.post("/api/abrechnungen", json={**neu, "von": "2025-01-01", "bis": "2025-12-31"})
    assert r.status_code == 400 and "Überschneidet" in r.get_json()["fehler"][0]
    r = client.post("/api/abrechnungen", json={**neu, "von": "2025-03-18", "bis": "2025-03-01"})
    assert r.status_code == 400

    r = client.put(f"/api/abrechnungen/{a['id']}", json={**neu, "kosten_brutto": "512,30"})
    assert r.get_json()["kosten_brutto"] == 512.3
    assert client.delete(f"/api/abrechnungen/{a['id']}").status_code == 200
    assert client.get("/api/abrechnungen").get_json() == []


def test_tarif_validierung(client):
    basis = {"medium": "gas", "gueltig_ab": "2025-03-04"}
    assert client.post("/api/tarife", json=basis).status_code == 400  # weder Preis noch Faktor
    assert client.post("/api/tarife", json={**basis, "brennwert": "11,2"}).status_code == 400
    r = client.post(
        "/api/tarife",
        json={
            "medium": "strom",
            "gueltig_ab": "2025-03-04",
            "arbeitspreis_ct_kwh": 25,
            "brennwert": 11,
        },
    )
    assert r.status_code == 400
    r = client.post(
        "/api/tarife",
        json={
            **basis,
            "arbeitspreis_ct_kwh": "9,8",
            "grundpreis_eur_jahr": "72",
            "teilbetrag_eur_monat": "95",
            "teilbetraege_pro_jahr": "11",
            "brennwert": "11,234",
            "zustandszahl": "0,9412",
        },
    )
    assert r.status_code == 201
    t = r.get_json()
    assert t["gas_faktor"] == pytest.approx(11.234 * 0.9412, abs=1e-4)
    assert t["teilbetraege_pro_jahr"] == 11
    assert client.post("/api/tarife", json={**basis, "arbeitspreis_ct_kwh": 9}).status_code == 409


def test_auswertung_endpunkt(client):
    for tag, s, g in (("01", 100, 10), ("15", 160, 40), ("29", 220, 70)):
        _post(client, zeitpunkt=f"2025-01-{tag}T08:00", strom=s, gas=g)
    for aufloesung in ("tag", "woche", "monat"):
        r = client.get(f"/api/auswertung?aufloesung={aufloesung}")
        assert r.status_code == 200
        assert r.get_json()["medien"]["strom"]["reihe"]
    assert client.get("/api/auswertung?aufloesung=jahr").status_code == 400


def test_ortswechsel_loescht_wettercache(app, client):
    r = client.put(
        "/api/einstellungen", json={"ort": {"lat": 48.2082, "lon": 16.3738, "name": "Wien"}}
    )
    assert r.get_json()["ort"] == {"lat": 48.21, "lon": 16.37, "name": "Wien"}
    with verbinden(app.config["DATABASE"]) as conn:
        repo.temperaturen_speichern(conn, [(date(2025, 1, 1), 1.5)], "archiv")
    assert client.get("/api/einstellungen").get_json()["wetter"]["tage"] == 1

    client.put("/api/einstellungen", json={"ort": {"lat": 48.21, "lon": 16.37, "name": "Wien"}})
    assert client.get("/api/einstellungen").get_json()["wetter"]["tage"] == 1  # gleicher Ort
    client.put("/api/einstellungen", json={"ort": {"lat": 47.07, "lon": 15.44, "name": "Graz"}})
    assert client.get("/api/einstellungen").get_json()["wetter"]["tage"] == 0

    assert client.put("/api/einstellungen", json={"hgt_grenze": 30}).status_code == 400
    assert (
        client.put("/api/einstellungen", json={"hgt_grenze": "15"}).get_json()["hgt_grenze"] == 15
    )


def test_wetter_ohne_netz_gibt_502(client, monkeypatch):
    client.put("/api/einstellungen", json={"ort": {"lat": 48.21, "lon": 16.37, "name": "Wien"}})

    def offline(*_a, **_k):
        raise wetter.WetterFehler("Open-Meteo nicht erreichbar")

    monkeypatch.setattr(wetter, "_get_json", offline)
    r = client.post("/api/wetter/aktualisieren")
    assert r.status_code == 502 and "nicht erreichbar" in r.get_json()["fehler"][0]


def test_export(client):
    _post(client, zeitpunkt="2025-01-01T08:00", strom="100,5", gas=10)
    _post(client, zeitpunkt="2025-01-08T08:00", strom="130,5")
    csv = client.get("/api/export.csv")
    text = csv.get_data(as_text=True)
    assert text.startswith("﻿Medium;Zeitpunkt")
    assert "strom;2025-01-08T08:00:00+01:00;130,500;kWh;;;30,000;30,00;7,00;4,29;" in text
    assert "attachment" in csv.headers["Content-Disposition"]
    daten = client.get("/api/export.json").get_json()
    assert {"ablesungen", "abrechnungen", "tarife", "einstellungen"} <= daten.keys()
