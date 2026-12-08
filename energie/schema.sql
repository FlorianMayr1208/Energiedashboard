-- Schema Version 1
-- Hinweis: keine Strichpunkte in Kommentaren, die Migration teilt an Anweisungsgrenzen.

CREATE TABLE ablesung (
    id            INTEGER PRIMARY KEY,
    medium        TEXT    NOT NULL CHECK (medium IN ('strom', 'gas')),
    zeitpunkt     TEXT    NOT NULL,  -- ISO 8601 in UTC
    stand         REAL    NOT NULL CHECK (stand >= 0),
    neuer_zaehler INTEGER NOT NULL DEFAULT 0 CHECK (neuer_zaehler IN (0, 1)),
    endstand_alt  REAL    CHECK (endstand_alt IS NULL OR endstand_alt >= 0),
    notiz         TEXT,
    erstellt      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (medium, zeitpunkt)
);

CREATE TABLE abrechnung (
    id            INTEGER PRIMARY KEY,
    medium        TEXT    NOT NULL CHECK (medium IN ('strom', 'gas')),
    von           TEXT    NOT NULL,  -- YYYY-MM-DD inklusive
    bis           TEXT    NOT NULL,  -- YYYY-MM-DD inklusive
    verbrauch_kwh REAL    NOT NULL CHECK (verbrauch_kwh >= 0),
    verbrauch_m3  REAL,
    kosten_brutto REAL,
    notiz         TEXT,
    CHECK (bis >= von),
    UNIQUE (medium, von)
);

CREATE TABLE tarif (
    id                    INTEGER PRIMARY KEY,
    medium                TEXT    NOT NULL CHECK (medium IN ('strom', 'gas')),
    gueltig_ab            TEXT    NOT NULL,  -- YYYY-MM-DD
    arbeitspreis_ct_kwh   REAL,
    grundpreis_eur_jahr   REAL,
    teilbetrag_eur_monat  REAL,
    teilbetraege_pro_jahr INTEGER NOT NULL DEFAULT 12,
    brennwert             REAL,
    zustandszahl          REAL,
    notiz                 TEXT,
    UNIQUE (medium, gueltig_ab)
);

CREATE TABLE wetter_tag (
    datum    TEXT PRIMARY KEY,  -- YYYY-MM-DD
    t_mittel REAL NOT NULL,
    quelle   TEXT NOT NULL      -- archiv oder aktuell
);

CREATE TABLE einstellung (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
