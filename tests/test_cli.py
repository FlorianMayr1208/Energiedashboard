from __future__ import annotations

import json


def test_status_backup_und_import(app, tmp_path):
    runner = app.test_cli_runner()

    leer = runner.invoke(args=["status"])
    assert leer.exit_code == 0, leer.output
    assert "Schema:       Version 1 von 1" in leer.output
    assert "Ablesungen:   strom 0" in leer.output
    assert "kein Standort gesetzt" in leer.output

    alt = tmp_path / "alt.json"
    alt.write_text(
        json.dumps(
            {
                "eintraege": [
                    {"datum": "2025-01-01 10:00:00", "strom": 100.0, "gas": 50.0},
                    {"datum": "2025-02-01 10:00:00", "strom": 200.0},
                ]
            }
        )
    )
    importiert = runner.invoke(args=["import-legacy", str(alt)])
    assert "3 Ablesungen importiert" in importiert.output
    assert "0 Ablesungen importiert" in runner.invoke(args=["import-legacy", str(alt)]).output

    status = runner.invoke(args=["status"]).output
    assert "strom 2, letzte 01.02.2025 10:00" in status
    assert "gas 1" in status

    backup = runner.invoke(args=["backup"])
    assert backup.exit_code == 0
    assert list((tmp_path / "backups").glob("energie-*.db"))
    assert "Backup:       1 vorhanden" in runner.invoke(args=["status"]).output

    wetter = runner.invoke(args=["wetter-update"])
    assert wetter.exit_code == 0
    assert "Kein Standort gesetzt" in wetter.output
