"""Kommandozeile: `flask --app energie <befehl>` (vom systemd-Timer genutzt)."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

import click
from flask import Flask

from . import legacy, wetter
from .backup import backup_erstellen
from .db import verbinden
from .zeit import heute


def register(app: Flask) -> None:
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
