"""JSON-API unter /api."""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import replace
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request

from . import __version__, repo, wetter
from . import berechnung as b
from .auswertung import Eingangsdaten, auswerten, tabellen
from .backup import backup_status
from .db import get_db
from .gasmodell import HgtParameter
from .modelle import MEDIEN, Ablesung, Abrechnung, Tarif
from .validierung import (
    Ungueltig,
    datum,
    ganzzahl,
    medium,
    text,
    wahrheitswert,
    zahl,
    zeitpunkt,
)
from .zeit import heute, iso_lokal, jetzt

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.errorhandler(Ungueltig)
def _ungueltig(exc: Ungueltig):
    return jsonify(fehler=[str(exc)]), 400


@bp.errorhandler(wetter.WetterFehler)
def _wetterfehler(exc: wetter.WetterFehler):
    return jsonify(fehler=[str(exc)]), 502


@bp.errorhandler(sqlite3.IntegrityError)
def _konflikt(exc: sqlite3.IntegrityError):
    return jsonify(fehler=[f"Widerspruch zu vorhandenen Daten: {exc}"]), 409


def _json() -> dict:
    daten = request.get_json(silent=True)
    if not isinstance(daten, dict):
        raise Ungueltig("JSON-Objekt erwartet.")
    return daten


def _nicht_gefunden():
    return jsonify(fehler=["Eintrag nicht gefunden."]), 404


def _hgt_parameter(einst: dict[str, str]) -> HgtParameter:
    return HgtParameter(
        innen=float(einst.get("hgt_innen", 20)), heizgrenze=float(einst.get("hgt_grenze", 12))
    )


def _eingangsdaten(conn: sqlite3.Connection) -> Eingangsdaten:
    return Eingangsdaten(
        ablesungen=repo.ablesungen(conn),
        abrechnungen=repo.abrechnungen(conn),
        tarife=repo.tarife(conn),
        temperaturen=repo.temperaturen(conn),
        hgt_parameter=_hgt_parameter(repo.einstellungen(conn)),
        jetzt=jetzt(),
    )


# ------------------------------------------------------------------ Auswertung


@bp.get("/auswertung")
def get_auswertung():
    aufloesung = request.args.get("aufloesung", "monat")
    if aufloesung not in b.AUFLOESUNGEN:
        raise Ungueltig("aufloesung muss tag, woche oder monat sein.")
    return jsonify(auswerten(_eingangsdaten(get_db()), aufloesung))


# ------------------------------------------------------------------ Ablesungen


@bp.get("/ablesungen")
def get_ablesungen():
    return jsonify(tabellen(_eingangsdaten(get_db())))


@bp.get("/eingabe-info")
def get_eingabe_info():
    conn = get_db()
    alle_tarife = repo.tarife(conn)
    ergebnis = {}
    for m in MEDIEN:
        ablesungen = repo.ablesungen(conn, m)
        faktor_am = b.faktor_funktion(m, alle_tarife)
        letzte = ablesungen[-1] if ablesungen else None
        ergebnis[m] = {
            "letzte": {"zeitpunkt": iso_lokal(letzte.zeitpunkt), "stand": letzte.stand}
            if letzte
            else None,
            "typisch_kwh_pro_tag": b.median_kwh_pro_tag(b.intervalle(ablesungen, faktor_am)),
            "faktor": faktor_am(jetzt()),
        }
    return jsonify(ergebnis)


def _ablesung_aus(medium_name: str, werte: object, zp, notiz: str | None) -> Ablesung | None:
    """Erlaubt `"strom": "12.345,6"` oder `"strom": {"stand": …, "neuer_zaehler": …}`."""
    feld = "Stromzähler" if medium_name == "strom" else "Gaszähler"
    if not isinstance(werte, dict):
        werte = {"stand": werte}
    stand = zahl(werte.get("stand"), feld, minimum=0)
    if stand is None:
        return None
    neuer = wahrheitswert(werte.get("neuer_zaehler", False))
    endstand = zahl(werte.get("endstand_alt"), f"{feld}: Endstand alter Zähler", minimum=0)
    return Ablesung(
        medium=medium_name,
        zeitpunkt=zp,
        stand=stand,
        neuer_zaehler=neuer,
        endstand_alt=endstand if neuer else None,
        notiz=notiz,
    )


def _pruefen(
    conn: sqlite3.Connection, neue: list[Ablesung], ausser_id: int | None, bestaetigt: bool
):
    """Gibt eine Fehlerantwort zurück oder None, wenn gespeichert werden darf."""
    tarife = repo.tarife(conn)
    fehler: list[str] = []
    warnungen: list[str] = []
    for a in neue:
        bestehende = [x for x in repo.ablesungen(conn, a.medium) if x.id != ausser_id]
        ergebnis = b.pruefe_ablesung(a, bestehende, b.faktor_funktion(a.medium, tarife), jetzt())
        fehler += ergebnis.fehler
        warnungen += ergebnis.warnungen
    if fehler:
        return jsonify(fehler=fehler), 400
    if warnungen and not bestaetigt:
        return jsonify(warnungen=warnungen, bestaetigung_noetig=True), 409
    return None


def _verbrauch_seit_vorher(conn: sqlite3.Connection, ablesung_id: int) -> dict | None:
    a = repo.ablesung(conn, ablesung_id)
    zeilen = tabellen(_eingangsdaten(conn))[a.medium]
    return next((z for z in zeilen if z["id"] == ablesung_id), None)


@bp.post("/ablesungen")
def post_ablesungen():
    daten = _json()
    zp = zeitpunkt(daten.get("zeitpunkt")) or jetzt().replace(microsecond=0)
    notiz = text(daten.get("notiz"))
    neue = [a for m in MEDIEN if (a := _ablesung_aus(m, daten.get(m), zp, notiz)) is not None]
    if not neue:
        raise Ungueltig("Bitte mindestens einen Zählerstand eingeben.")
    conn = get_db()
    if antwort := _pruefen(conn, neue, None, wahrheitswert(daten.get("bestaetigt"))):
        return antwort
    with conn:
        ids = [repo.ablesung_anlegen(conn, a) for a in neue]
    return jsonify(gespeichert=[_verbrauch_seit_vorher(conn, i) for i in ids]), 201


@bp.put("/ablesungen/<int:ablesung_id>")
def put_ablesung(ablesung_id: int):
    conn = get_db()
    alt = repo.ablesung(conn, ablesung_id)
    if alt is None:
        return _nicht_gefunden()
    daten = _json()
    zp = zeitpunkt(daten.get("zeitpunkt")) or alt.zeitpunkt
    neu = _ablesung_aus(alt.medium, daten, zp, text(daten.get("notiz")))
    if neu is None:
        raise Ungueltig("Zählerstand fehlt.")
    if antwort := _pruefen(conn, [neu], ablesung_id, wahrheitswert(daten.get("bestaetigt"))):
        return antwort
    with conn:
        repo.ablesung_aendern(conn, ablesung_id, neu)
    return jsonify(gespeichert=_verbrauch_seit_vorher(conn, ablesung_id))


@bp.delete("/ablesungen/<int:ablesung_id>")
def delete_ablesung(ablesung_id: int):
    conn = get_db()
    with conn:
        if not repo.ablesung_loeschen(conn, ablesung_id):
            return _nicht_gefunden()
    return jsonify(geloescht=ablesung_id)


# ---------------------------------------------------------------- Abrechnungen


def _abrechnung_json(a: Abrechnung) -> dict:
    return {
        "id": a.id,
        "medium": a.medium,
        "von": a.von.isoformat(),
        "bis": a.bis.isoformat(),
        "tage": a.tage,
        "verbrauch_kwh": a.verbrauch_kwh,
        "verbrauch_m3": a.verbrauch_m3,
        "kwh_pro_tag": round(a.kwh_pro_tag, 2),
        "kosten_brutto": a.kosten_brutto,
        "notiz": a.notiz,
    }


def _abrechnung_aus(daten: dict, conn: sqlite3.Connection, ausser_id: int | None) -> Abrechnung:
    a = Abrechnung(
        medium=medium(daten.get("medium")),
        von=datum(daten.get("von"), "Von"),
        bis=datum(daten.get("bis"), "Bis"),
        verbrauch_kwh=zahl(daten.get("verbrauch_kwh"), "Verbrauch (kWh)", pflicht=True, minimum=0),
        verbrauch_m3=zahl(daten.get("verbrauch_m3"), "Verbrauch (m³)", minimum=0),
        kosten_brutto=zahl(daten.get("kosten_brutto"), "Kosten"),
        notiz=text(daten.get("notiz")),
    )
    if a.bis < a.von:
        raise Ungueltig("„Bis“ liegt vor „Von“.")
    for x in repo.abrechnungen(conn, a.medium):
        if x.id != ausser_id and x.von <= a.bis and a.von <= x.bis:
            raise Ungueltig(
                f"Überschneidet sich mit der Abrechnung {x.von:%d.%m.%Y}–{x.bis:%d.%m.%Y}."
            )
    return a


@bp.get("/abrechnungen")
def get_abrechnungen():
    return jsonify([_abrechnung_json(a) for a in repo.abrechnungen(get_db())])


@bp.post("/abrechnungen")
def post_abrechnung():
    conn = get_db()
    a = _abrechnung_aus(_json(), conn, None)
    with conn:
        neue_id = repo.abrechnung_anlegen(conn, a)
    return jsonify(_abrechnung_json(replace(a, id=neue_id))), 201


@bp.put("/abrechnungen/<int:abrechnung_id>")
def put_abrechnung(abrechnung_id: int):
    conn = get_db()
    if repo.abrechnung(conn, abrechnung_id) is None:
        return _nicht_gefunden()
    a = _abrechnung_aus(_json(), conn, abrechnung_id)
    with conn:
        repo.abrechnung_aendern(conn, abrechnung_id, a)
    return jsonify(_abrechnung_json(replace(a, id=abrechnung_id)))


@bp.delete("/abrechnungen/<int:abrechnung_id>")
def delete_abrechnung(abrechnung_id: int):
    conn = get_db()
    with conn:
        if not repo.abrechnung_loeschen(conn, abrechnung_id):
            return _nicht_gefunden()
    return jsonify(geloescht=abrechnung_id)


# ---------------------------------------------------------------------- Tarife


def _tarif_json(t: Tarif) -> dict:
    return {
        "id": t.id,
        "medium": t.medium,
        "gueltig_ab": t.gueltig_ab.isoformat(),
        "arbeitspreis_ct_kwh": t.arbeitspreis_ct_kwh,
        "grundpreis_eur_jahr": t.grundpreis_eur_jahr,
        "teilbetrag_eur_monat": t.teilbetrag_eur_monat,
        "teilbetraege_pro_jahr": t.teilbetraege_pro_jahr,
        "brennwert": t.brennwert,
        "zustandszahl": t.zustandszahl,
        "gas_faktor": round(t.gas_faktor, 4) if t.gas_faktor else None,
        "notiz": t.notiz,
    }


def _tarif_aus(daten: dict) -> Tarif:
    m = medium(daten.get("medium"))
    brennwert = zahl(daten.get("brennwert"), "Brennwert", minimum=0)
    zustandszahl = zahl(daten.get("zustandszahl"), "Zustandszahl", minimum=0)
    if m == "strom" and (brennwert is not None or zustandszahl is not None):
        raise Ungueltig("Brennwert und Zustandszahl gibt es nur bei Gas.")
    if (brennwert is None) != (zustandszahl is None):
        raise Ungueltig("Brennwert und Zustandszahl bitte gemeinsam angeben.")
    if brennwert is not None and not 8 <= brennwert <= 14:
        raise Ungueltig("Brennwert liegt üblicherweise zwischen 8 und 14 kWh/m³.")
    if zustandszahl is not None and not 0.8 <= zustandszahl <= 1.05:
        raise Ungueltig("Zustandszahl liegt üblicherweise zwischen 0,80 und 1,05.")
    t = Tarif(
        medium=m,
        gueltig_ab=datum(daten.get("gueltig_ab"), "Gültig ab"),
        arbeitspreis_ct_kwh=zahl(daten.get("arbeitspreis_ct_kwh"), "Arbeitspreis", minimum=0),
        grundpreis_eur_jahr=zahl(daten.get("grundpreis_eur_jahr"), "Grundpreis", minimum=0),
        teilbetrag_eur_monat=zahl(daten.get("teilbetrag_eur_monat"), "Teilbetrag", minimum=0),
        teilbetraege_pro_jahr=ganzzahl(
            daten.get("teilbetraege_pro_jahr"), "Teilbeträge pro Jahr", 1, 12, 12
        ),
        brennwert=brennwert,
        zustandszahl=zustandszahl,
        notiz=text(daten.get("notiz")),
    )
    if not t.hat_preise and t.gas_faktor is None:
        raise Ungueltig("Bitte Arbeitspreis oder (bei Gas) Brennwert und Zustandszahl angeben.")
    return t


@bp.get("/tarife")
def get_tarife():
    return jsonify([_tarif_json(t) for t in repo.tarife(get_db())])


@bp.post("/tarife")
def post_tarif():
    conn = get_db()
    t = _tarif_aus(_json())
    with conn:
        neue_id = repo.tarif_anlegen(conn, t)
    return jsonify(_tarif_json(replace(t, id=neue_id))), 201


@bp.put("/tarife/<int:tarif_id>")
def put_tarif(tarif_id: int):
    conn = get_db()
    if repo.tarif(conn, tarif_id) is None:
        return _nicht_gefunden()
    t = _tarif_aus(_json())
    with conn:
        repo.tarif_aendern(conn, tarif_id, t)
    return jsonify(_tarif_json(replace(t, id=tarif_id)))


@bp.delete("/tarife/<int:tarif_id>")
def delete_tarif(tarif_id: int):
    conn = get_db()
    with conn:
        if not repo.tarif_loeschen(conn, tarif_id):
            return _nicht_gefunden()
    return jsonify(geloescht=tarif_id)


# --------------------------------------------------------------- Einstellungen


def _einstellungen_json(conn: sqlite3.Connection) -> dict:
    e = repo.einstellungen(conn)
    temperaturen = repo.temperaturen(conn)
    ort = wetter.standort(conn)
    return {
        "version": __version__,
        "ort": {"lat": ort[0], "lon": ort[1], "name": ort[2]} if ort else None,
        "hgt_innen": float(e.get("hgt_innen", 20)),
        "hgt_grenze": float(e.get("hgt_grenze", 12)),
        "wetter": {
            "aktualisiert": e.get("wetter_aktualisiert"),
            "tage": len(temperaturen),
            "erster_tag": min(temperaturen).isoformat() if temperaturen else None,
            "letzter_tag": max(temperaturen).isoformat() if temperaturen else None,
        },
        "backup": {
            **backup_status(Path(current_app.config["BACKUP_DIR"])),
            "verzeichnis": str(current_app.config["BACKUP_DIR"]),
        },
    }


@bp.get("/einstellungen")
def get_einstellungen():
    return jsonify(_einstellungen_json(get_db()))


@bp.put("/einstellungen")
def put_einstellungen():
    daten = _json()
    conn = get_db()
    with conn:
        if "ort" in daten:
            ort = daten["ort"]
            alt = wetter.standort(conn)
            if ort is None:
                for k in ("ort_lat", "ort_lon", "ort_name"):
                    repo.einstellung_setzen(conn, k, None)
            else:
                if not isinstance(ort, dict):
                    raise Ungueltig("Ort: Objekt mit lat, lon und name erwartet.")
                lat = zahl(ort.get("lat"), "Breitengrad", pflicht=True)
                lon = zahl(ort.get("lon"), "Längengrad", pflicht=True)
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise Ungueltig("Koordinaten außerhalb des gültigen Bereichs.")
                lat, lon = round(lat, 2), round(lon, 2)
                repo.einstellung_setzen(conn, "ort_lat", str(lat))
                repo.einstellung_setzen(conn, "ort_lon", str(lon))
                repo.einstellung_setzen(conn, "ort_name", text(ort.get("name"), 100) or "")
                if alt is None or (alt[0], alt[1]) != (lat, lon):
                    repo.temperaturen_loeschen(conn)  # Wetter gilt nur für den alten Ort
        if "hgt_innen" in daten:
            innen = zahl(daten["hgt_innen"], "Raumtemperatur", pflicht=True)
            if not 15 <= innen <= 24:
                raise Ungueltig("Raumtemperatur für Heizgradtage: 15 bis 24 °C.")
            repo.einstellung_setzen(conn, "hgt_innen", str(innen))
        if "hgt_grenze" in daten:
            grenze = zahl(daten["hgt_grenze"], "Heizgrenze", pflicht=True)
            if not 8 <= grenze <= 20:
                raise Ungueltig("Heizgrenztemperatur: 8 bis 20 °C.")
            repo.einstellung_setzen(conn, "hgt_grenze", str(grenze))
    return jsonify(_einstellungen_json(conn))


@bp.get("/orte")
def get_orte():
    name = (request.args.get("q") or "").strip()
    if len(name) < 2:
        raise Ungueltig("Bitte mindestens zwei Buchstaben eingeben.")
    return jsonify(wetter.ort_suchen(name))


@bp.post("/wetter/aktualisieren")
def post_wetter_aktualisieren():
    conn = get_db()
    ergebnis = wetter.aktualisieren(conn, heute(), current_app.config["WETTER_JAHRE"])
    return jsonify(ergebnis)


# ---------------------------------------------------------------------- Export


@bp.get("/export.json")
def export_json():
    conn = get_db()
    daten = {
        "version": __version__,
        "exportiert": iso_lokal(jetzt()),
        "ablesungen": tabellen(_eingangsdaten(conn)),
        "abrechnungen": [_abrechnung_json(a) for a in repo.abrechnungen(conn)],
        "tarife": [_tarif_json(t) for t in repo.tarife(conn)],
        "einstellungen": {
            k: v for k, v in repo.einstellungen(conn).items() if not k.startswith("wetter_")
        },
    }
    antwort = jsonify(daten)
    antwort.headers["Content-Disposition"] = (
        f'attachment; filename="energiedashboard-{heute():%Y-%m-%d}.json"'
    )
    return antwort


def _de(x: float | None, stellen: int = 3) -> str:
    return "" if x is None else f"{x:.{stellen}f}".replace(".", ",")


@bp.get("/export.csv")
def export_csv():
    """Semikolon + Dezimalkomma + BOM: öffnet sich in Excel (de-AT) direkt richtig."""
    puffer = io.StringIO()
    schreiber = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    schreiber.writerow(
        [
            "Medium",
            "Zeitpunkt",
            "Zählerstand",
            "Einheit",
            "Neuer Zähler",
            "Endstand alt",
            "Differenz",
            "kWh",
            "Tage",
            "kWh/Tag",
            "Notiz",
        ]
    )
    for m, zeilen in tabellen(_eingangsdaten(get_db())).items():
        for z in reversed(zeilen):
            schreiber.writerow(
                [
                    m,
                    z["zeitpunkt"],
                    _de(z["stand"]),
                    "kWh" if m == "strom" else "m³",
                    "ja" if z["neuer_zaehler"] else "",
                    _de(z["endstand_alt"]),
                    _de(z["differenz"]),
                    _de(z["kwh"], 2),
                    _de(z["tage"], 2),
                    _de(z["kwh_pro_tag"], 2),
                    z["notiz"] or "",
                ]
            )
    return Response(
        "﻿" + puffer.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="ablesungen-{heute():%Y-%m-%d}.csv"'
        },
    )
