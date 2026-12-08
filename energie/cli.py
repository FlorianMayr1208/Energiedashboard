"""Kommandozeile: `flask --app energie <befehl>` (vom systemd-Timer genutzt)."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

import click
from flask import Flask

from . import legacy, repo, wetter
from .backup import backup_erstellen, backup_status
from .db import MIGRATIONEN, verbinden
from .zeit import TZ, aus_db, heute


def register(app: Flask) -> None:
    @app.cli.command("status")
    def status_befehl() -> None:
        """Kurzübersicht: Datenbank, Datenbestand, letztes Backup, Wetter-Cache."""
        with closing(verbinden(app.config["DATABASE"])) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]

            def anzahl(tabelle: str) -> int:
                return conn.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0]

            ablesungen = {
                r["medium"]: (r["n"], r["letzte"])
                for r in conn.execute(
                    "SELECT medium, COUNT(*) AS n, MAX(zeitpunkt) AS letzte "
                    "FROM ablesung GROUP BY medium"
                )
            }
            ort = wetter.standort(conn)
            wetter_tage = anzahl("wetter_tag")
            archiv_bis = repo.letzter_archivtag(conn)
            abrechnungen, tarife = anzahl("abrechnung"), anzahl("tarif")
        backup = backup_status(Path(app.config["BACKUP_DIR"]))

        click.echo(f"Datenbank:    {app.config['DATABASE']}")
        click.echo(f"Schema:       Version {version} von {len(MIGRATIONEN)}")
        for medium in ("strom", "gas"):
            n, letzte = ablesungen.get(medium, (0, None))
            zuletzt = f", letzte {aus_db(letzte).astimezone(TZ):%d.%m.%Y %H:%M}" if letzte else ""
            click.echo(f"Ablesungen:   {medium} {n}{zuletzt}")
        click.echo(f"Abrechnungen: {abrechnungen} · Tarife: {tarife}")
        click.echo(
            f"Backup:       {backup['anzahl']} vorhanden"
            + (f", letztes {backup['datei']}" if backup["datei"] else "")
        )
        click.echo(
            f"Wetter:       {ort[2] or 'Standort gesetzt'}, {wetter_tage} Tage, Archiv bis "
            f"{archiv_bis:%d.%m.%Y}"
            if ort and archiv_bis
            else f"Wetter:       {'kein Standort gesetzt' if not ort else 'noch nicht geladen'}"
        )

    @app.cli.command("backup")
    def backup_befehl() -> None:
        """Sicherung der Datenbank nach data/backups/ (ältere werden aufgeräumt)."""
        ziel = backup_erstellen(
            Path(app.config["DATABASE"]),
            Path(app.config["BACKUP_DIR"]),
            app.config["BACKUP_BEHALTEN"],
        )
        click.echo(f"Backup erstellt: {ziel}")

    @app.cli.command("wetter-update")
    def wetter_befehl() -> None:
        """Temperaturen von Open-Meteo nachladen (für Heizgradtage)."""
        with closing(verbinden(app.config["DATABASE"])) as conn:
            if wetter.standort(conn) is None:
                click.echo("Kein Standort gesetzt – übersprungen.")
                return
            try:
                ergebnis = wetter.aktualisieren(conn, heute(), app.config["WETTER_JAHRE"])
            except wetter.WetterFehler as exc:
                raise click.ClickException(str(exc)) from exc
        click.echo(f"Wetter aktualisiert: {ergebnis}")

    @app.cli.command("import-legacy")
    @click.argument("pfad", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    def import_befehl(pfad: Path) -> None:
        """Ablesungen aus einer alten verbrauch.json übernehmen (doppelte werden übersprungen)."""
        with closing(verbinden(app.config["DATABASE"])) as conn, conn:
            neu = legacy.ablesungen_importieren(conn, pfad)
        click.echo(f"{neu} Ablesungen importiert.")
