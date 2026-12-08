"""Datenbankzugriffe. Schreibende Funktionen committen nicht – Aufrufer nutzen `with conn:`."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date

from .modelle import Ablesung, Abrechnung, Tarif
from .zeit import aus_db, zu_db

# ---------------------------------------------------------------- Ablesungen


def _ablesung(row: sqlite3.Row) -> Ablesung:
    return Ablesung(
        id=row["id"],
        medium=row["medium"],
        zeitpunkt=aus_db(row["zeitpunkt"]),
        stand=row["stand"],
        neuer_zaehler=bool(row["neuer_zaehler"]),
        endstand_alt=row["endstand_alt"],
        notiz=row["notiz"],
    )


def ablesungen(conn: sqlite3.Connection, medium: str | None = None) -> list[Ablesung]:
    sql = "SELECT * FROM ablesung"
    params: tuple = ()
    if medium:
        sql += " WHERE medium = ?"
        params = (medium,)
    rows = conn.execute(sql + " ORDER BY zeitpunkt, medium", params).fetchall()
    return [_ablesung(r) for r in rows]


def ablesung(conn: sqlite3.Connection, ablesung_id: int) -> Ablesung | None:
    row = conn.execute("SELECT * FROM ablesung WHERE id = ?", (ablesung_id,)).fetchone()
    return _ablesung(row) if row else None


def _ablesung_werte(a: Ablesung) -> tuple:
    return (
        a.medium,
        zu_db(a.zeitpunkt),
        a.stand,
        int(a.neuer_zaehler),
        a.endstand_alt if a.neuer_zaehler else None,
        a.notiz,
    )


def ablesung_anlegen(conn: sqlite3.Connection, a: Ablesung, ignorieren: bool = False) -> int | None:
    verb = "INSERT OR IGNORE" if ignorieren else "INSERT"
    cur = conn.execute(
        f"{verb} INTO ablesung (medium, zeitpunkt, stand, neuer_zaehler, endstand_alt, notiz)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        _ablesung_werte(a),
    )
    return cur.lastrowid if cur.rowcount else None


def ablesung_aendern(conn: sqlite3.Connection, ablesung_id: int, a: Ablesung) -> bool:
    cur = conn.execute(
        "UPDATE ablesung SET medium = ?, zeitpunkt = ?, stand = ?, neuer_zaehler = ?,"
        " endstand_alt = ?, notiz = ? WHERE id = ?",
        (*_ablesung_werte(a), ablesung_id),
    )
    return cur.rowcount > 0


def ablesung_loeschen(conn: sqlite3.Connection, ablesung_id: int) -> bool:
    return conn.execute("DELETE FROM ablesung WHERE id = ?", (ablesung_id,)).rowcount > 0


# -------------------------------------------------------------- Abrechnungen


def _abrechnung(row: sqlite3.Row) -> Abrechnung:
    return Abrechnung(
        id=row["id"],
        medium=row["medium"],
        von=date.fromisoformat(row["von"]),
        bis=date.fromisoformat(row["bis"]),
        verbrauch_kwh=row["verbrauch_kwh"],
        verbrauch_m3=row["verbrauch_m3"],
        kosten_brutto=row["kosten_brutto"],
        notiz=row["notiz"],
    )


def abrechnungen(conn: sqlite3.Connection, medium: str | None = None) -> list[Abrechnung]:
    sql = "SELECT * FROM abrechnung"
    params: tuple = ()
    if medium:
        sql += " WHERE medium = ?"
        params = (medium,)
    return [_abrechnung(r) for r in conn.execute(sql + " ORDER BY medium, von", params)]


def abrechnung(conn: sqlite3.Connection, abrechnung_id: int) -> Abrechnung | None:
    row = conn.execute("SELECT * FROM abrechnung WHERE id = ?", (abrechnung_id,)).fetchone()
    return _abrechnung(row) if row else None


def _abrechnung_werte(a: Abrechnung) -> tuple:
    return (
        a.medium,
        a.von.isoformat(),
        a.bis.isoformat(),
        a.verbrauch_kwh,
        a.verbrauch_m3,
        a.kosten_brutto,
        a.notiz,
    )


def abrechnung_anlegen(conn: sqlite3.Connection, a: Abrechnung, ignorieren: bool = False):
    verb = "INSERT OR IGNORE" if ignorieren else "INSERT"
    cur = conn.execute(
        f"{verb} INTO abrechnung (medium, von, bis, verbrauch_kwh, verbrauch_m3, kosten_brutto,"
        " notiz) VALUES (?, ?, ?, ?, ?, ?, ?)",
        _abrechnung_werte(a),
    )
    return cur.lastrowid if cur.rowcount else None


def abrechnung_aendern(conn: sqlite3.Connection, abrechnung_id: int, a: Abrechnung) -> bool:
    cur = conn.execute(
        "UPDATE abrechnung SET medium = ?, von = ?, bis = ?, verbrauch_kwh = ?, verbrauch_m3 = ?,"
        " kosten_brutto = ?, notiz = ? WHERE id = ?",
        (*_abrechnung_werte(a), abrechnung_id),
    )
    return cur.rowcount > 0


def abrechnung_loeschen(conn: sqlite3.Connection, abrechnung_id: int) -> bool:
    return conn.execute("DELETE FROM abrechnung WHERE id = ?", (abrechnung_id,)).rowcount > 0


# -------------------------------------------------------------------- Tarife

_TARIF_FELDER = (
    "medium",
    "gueltig_ab",
    "arbeitspreis_ct_kwh",
    "grundpreis_eur_jahr",
    "teilbetrag_eur_monat",
    "teilbetraege_pro_jahr",
    "brennwert",
    "zustandszahl",
    "notiz",
)


def _tarif(row: sqlite3.Row) -> Tarif:
    werte = {f: row[f] for f in _TARIF_FELDER}
    werte["gueltig_ab"] = date.fromisoformat(werte["gueltig_ab"])
    return Tarif(id=row["id"], **werte)


def tarife(conn: sqlite3.Connection, medium: str | None = None) -> list[Tarif]:
    sql = "SELECT * FROM tarif"
    params: tuple = ()
    if medium:
        sql += " WHERE medium = ?"
        params = (medium,)
    return [_tarif(r) for r in conn.execute(sql + " ORDER BY medium, gueltig_ab", params)]


def tarif(conn: sqlite3.Connection, tarif_id: int) -> Tarif | None:
    row = conn.execute("SELECT * FROM tarif WHERE id = ?", (tarif_id,)).fetchone()
    return _tarif(row) if row else None


def _tarif_werte(t: Tarif) -> tuple:
    werte = [getattr(t, f) for f in _TARIF_FELDER]
    werte[1] = t.gueltig_ab.isoformat()
    return tuple(werte)


def tarif_anlegen(conn: sqlite3.Connection, t: Tarif, ignorieren: bool = False) -> int | None:
    verb = "INSERT OR IGNORE" if ignorieren else "INSERT"
    platzhalter = ", ".join("?" for _ in _TARIF_FELDER)
    cur = conn.execute(
        f"{verb} INTO tarif ({', '.join(_TARIF_FELDER)}) VALUES ({platzhalter})", _tarif_werte(t)
    )
    return cur.lastrowid if cur.rowcount else None


def tarif_aendern(conn: sqlite3.Connection, tarif_id: int, t: Tarif) -> bool:
    zuweisung = ", ".join(f"{f} = ?" for f in _TARIF_FELDER)
    cur = conn.execute(f"UPDATE tarif SET {zuweisung} WHERE id = ?", (*_tarif_werte(t), tarif_id))
    return cur.rowcount > 0


def tarif_loeschen(conn: sqlite3.Connection, tarif_id: int) -> bool:
    return conn.execute("DELETE FROM tarif WHERE id = ?", (tarif_id,)).rowcount > 0


# ---------------------------------------------------------------- Einstellungen


def einstellungen(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM einstellung")}


def einstellung(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM einstellung WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def einstellung_setzen(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    if value is None:
        conn.execute("DELETE FROM einstellung WHERE key = ?", (key,))
    else:
        conn.execute(
            "INSERT INTO einstellung (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


# ----------------------------------------------------------------------- Wetter


def temperaturen(conn: sqlite3.Connection) -> dict[date, float]:
    return {
        date.fromisoformat(r["datum"]): r["t_mittel"]
        for r in conn.execute("SELECT datum, t_mittel FROM wetter_tag ORDER BY datum")
    }


def temperaturen_speichern(
    conn: sqlite3.Connection, werte: Iterable[tuple[date, float]], quelle: str
) -> int:
    """Archivwerte überschreiben immer, vorläufige Werte nur andere vorläufige."""
    if quelle == "archiv":
        sql = (
            "INSERT INTO wetter_tag (datum, t_mittel, quelle) VALUES (?, ?, ?)"
            " ON CONFLICT(datum) DO UPDATE"
            " SET t_mittel = excluded.t_mittel, quelle = excluded.quelle"
        )
    else:
        sql = (
            "INSERT INTO wetter_tag (datum, t_mittel, quelle) VALUES (?, ?, ?)"
            " ON CONFLICT(datum) DO UPDATE SET t_mittel = excluded.t_mittel"
            " WHERE wetter_tag.quelle != 'archiv'"
        )
    daten = [(d.isoformat(), t, quelle) for d, t in werte]
    conn.executemany(sql, daten)
    return len(daten)


def letzter_archivtag(conn: sqlite3.Connection) -> date | None:
    row = conn.execute("SELECT MAX(datum) AS d FROM wetter_tag WHERE quelle = 'archiv'").fetchone()
    return date.fromisoformat(row["d"]) if row and row["d"] else None


def temperaturen_loeschen(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM wetter_tag")
