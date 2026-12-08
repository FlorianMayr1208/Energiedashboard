# ⚡ Energiedashboard

Strom- und Gaszähler am Handy ablesen, Verbrauch auswerten und die nächste Jahresabrechnung
abschätzen. Läuft als kleine Flask-App am Raspberry Pi im Heimnetz.

- **Ablesen** (`/eingabe`): Zählerstände eintippen, sofort „+X kWh seit letzter Ablesung“.
  Tippfehler (kleinerer Stand, Ausreißer) werden erkannt, Zählertausch ist vorgesehen.
- **Auswerten** (`/`): Ø je Tag in der laufenden Abrechnungsperiode, Vergleich mit letzter
  Abrechnung, Vorjahr und Langzeit-Ø. Gas **witterungsbereinigt** über Heizgradtage.
  Verlauf je Tag/Woche/Monat, Periodenvergleich, alle Ablesungen bearbeiten oder löschen.
- **Prognose & Kosten**: Jahresverbrauch und Kosten bis Periodenende, voraussichtliche
  Nachzahlung oder Gutschrift gegenüber den Teilbeträgen.
- **Verwalten** (`/verwaltung`): Jahresabrechnungen und Tarife erfassen, Standort für die
  Wetterdaten, Export als CSV/JSON, Backup-Status.

## Installation am Raspberry Pi

Voraussetzung: Raspberry Pi OS **Bookworm oder neuer** (Python ≥ 3.11) und SSH-Zugang.

### Vom Mac aus (empfohlen)

```bash
./deploy/deploy.sh pi@raspberrypi.local
```

Das Skript führt die Tests aus, überträgt den Projektstand per `rsync` nach
`~/Energiedashboard` am Pi und startet dort `deploy/install.sh`. `data/`, `.venv/` und `.git/`
am Pi werden dabei nie verändert. Alte Programmdateien (z. B. `app.py`) werden entfernt.

| Variable | Wirkung |
|---|---|
| `PROBELAUF=1` | zeigt nur, welche Dateien `rsync` ändern würde |
| `OHNE_TESTS=1` | überspringt `pytest` |
| `ENERGIE_PI`, `ENERGIE_ORDNER` | Standardziel statt `pi@raspberrypi.local` / `Energiedashboard` |

### Direkt am Pi

```bash
cd ~/Energiedashboard          # git clone … bzw. git pull
./deploy/install.sh            # als normaler Benutzer, nicht mit sudo
```

`install.sh` kann beliebig oft laufen und macht bei jedem Update dasselbe:

1. sichert eine vorhandene Datenbank nach `data/backups/vor-update-….db` (die letzten 5 bleiben),
2. legt `.venv/` an und installiert die App samt Abhängigkeiten,
3. migriert die Datenbank und zeigt `flask status`,
4. installiert die systemd-Units aus `deploy/` und startet den Dienst neu,
5. prüft, dass die App antwortet, und zeigt die Adresse.

Port ändern: `ENERGIE_PORT=8080 ./deploy/install.sh` (Standard 5001).

### Umstieg von Version 1

Beim ersten Start mit leerer Datenbank übernimmt die App automatisch:

- alle Ablesungen aus `data/verbrauch.json`, getrennt nach Strom und Gas. Die Datei selbst
  bleibt unverändert liegen und wird kein zweites Mal importiert.
- die sechs bisher im Code hinterlegten Jahresabrechnungen 2022–2025,
- einen Gastarif ab 23.03.2022 mit Brennwert 11,493 und Zustandszahl 0,947.

Der alte systemd-Dienst gleichen Namens (`python3 app.py`) wird durch den neuen ersetzt.
Eine bereits am Handy installierte App funktioniert weiter. Der alte Service Worker räumt sich
beim nächsten Öffnen selbst ab.

Danach in **Verwaltung**:

1. **Standort** suchen und speichern: lädt 20 Jahre Tagestemperaturen von Open-Meteo
   (ohne Konto, nur Ort auf 2 Nachkommastellen) für die Gas-Witterungsbereinigung.
2. **Tarife** mit Arbeitspreis, Grundpreis und Teilbetrag ergänzen, sonst gibt es keine
   Kostenprognose.

Weitere alte JSON-Dateien: `flask --app energie import-legacy pfad/zu/verbrauch.json`
(doppelte Ablesungen werden übersprungen).

## Als App am Handy

Start-Adresse ist `http://<pi-adresse>:5001/eingabe`. `install.sh` zeigt sie am Ende an.

- **iPhone (Safari):** Teilen → „Zum Home-Bildschirm“ → Hinzufügen.
- **Android (Chrome):** Menü ⋮ → „Zum Startbildschirm hinzufügen“ bzw. „App installieren“.

**Offline-Anzeige braucht HTTPS.** Browser aktivieren Service Worker nur über HTTPS oder
`localhost`. Über `http://192.168.…` funktioniert die App normal, zeigt ohne Verbindung zum Pi
aber nichts an. Der einfachste Weg zu HTTPS ist [Tailscale](https://tailscale.com) am Pi und am
Handy: `sudo tailscale serve --bg 5001` liefert eine Adresse `https://<pi>.<tailnet>.ts.net`
mit gültigem Zertifikat, die auch unterwegs erreichbar ist. Dann zeigt das Dashboard offline
den letzten Stand (mit Hinweis), und Android bietet die echte App-Installation an.

## Bedienung

**Ablesen:** Zeitpunkt ist mit „jetzt“ vorbelegt und lässt sich für nachgetragene Werte ändern.
Zahlen wie `12.345,6`, `12345,6` oder `12345.6` werden alle verstanden. Mindestens ein Zähler
genügt.

- *Stand kleiner als zuletzt* → wird abgelehnt, außer „Zähler getauscht“ ist angehakt. Dann
  optional den Endstand des alten Zählers angeben, damit der Verbrauch bis zum Tausch zählt.
- *Ungewöhnlich hoher Verbrauch* (mehr als 3× der übliche Tageswert) → Rückfrage, Speichern
  nach Bestätigung möglich.

**Neue Jahresabrechnung:** In Verwaltung → Abrechnungen mit Zeitraum und kWh erfassen
(optional Kosten, bei Gas auch m³). Ab dann beginnt die laufende Periode am Tag nach dem Ende
dieser Abrechnung, und die Prognose rechnet auf ein Jahr später hoch. Ändern sich Preise,
Brennwert oder Zustandszahl, einen neuen Tarif mit „gültig ab“ anlegen. Alte Werte bleiben für
ihre Zeiträume erhalten.

## Wie gerechnet wird

- **Verbrauch je Zähler:** Differenz aufeinanderfolgender Ablesungen *desselben* Zählers. Ein
  Zählertausch unterbricht die Kette. Gas m³ → kWh mit Brennwert × Zustandszahl des Tarifs, der
  zum jeweiligen Zeitpunkt gilt.
- **Tageswerte:** Jedes Intervall wird zeitanteilig auf die Kalendertage verteilt (auf die
  Sekunde, Ortszeit Wien). Alle Summen für Wochen, Monate und Perioden kommen aus dieser
  Tagesreihe. Bei Teilzeiträumen ohne Ablesung wird die Abdeckung angezeigt.
- **Durchschnitte** sind gewichtet: Σ kWh / Σ Tage (nicht Mittel von Mittelwerten).
- **Gas witterungsbereinigt:** Heizgradtage nach österreichischer Definition HGT 20/12
  (Σ 20 °C − Tagesmittel an Tagen unter 12 °C, einstellbar). Aus den eigenen Intervallen wird
  `kWh = a · Tage + b · HGT` geschätzt (a = Grundlast für Warmwasser/Kochen, b = kWh je
  Heizgradtag). Solange die Ablesungen noch kein Jahr abdecken, fließen auch die Abrechnungen
  ein. Bereinigt heißt: `kWh − b · (HGT_ist − HGT_normal)`, wobei die Normalwerte das
  20-Jahres-Mittel je Kalendertag sind. Verglichen wird der daraus hochgerechnete Ganzjahres-Ø.
  Ein Sommer-Ø wird also nicht mit einem Winter-Ø verglichen. Bei weniger als 4 Beobachtungen
  ist das Modell als „vorläufig“ markiert.
- **Prognose bis Periodenende:** gemessene Tage plus erwartete Resttage (Gas: Grundlast +
  b × normale Heizgradtage; Strom: Ø der laufenden Periode, bei weniger als 14 Tagen der
  letzten 365 Tage bzw. der letzten Abrechnung).
- **Kosten:** je Tag Arbeitspreis × kWh + Grundpreis / Jahrestage, jeweils mit dem gültigen
  Tarif. Saldo = Prognosekosten − Teilbeträge der Periode (positiv = Nachzahlung). Preise als
  Bruttowerte inkl. Netz und Abgaben eingeben.

## Daten und Sicherung

Alles liegt in `data/` (am Pi per `ENERGIE_DATA_DIR` gesetzt):

| Datei | Inhalt |
|---|---|
| `energie.db` | SQLite: Ablesungen, Abrechnungen, Tarife, Einstellungen, Wetter-Cache |
| `backups/energie-JJJJ-MM-TT.db` | tägliche Sicherung um ca. 3 Uhr, 30 Stück werden behalten |
| `backups/vor-update-….db` | Sicherung vor jedem `install.sh`, 5 Stück |
| `verbrauch.json` | Altdaten aus Version 1 (nur gelesen) |

Der Timer `energiedashboard-tasks.timer` erstellt täglich ein Backup und lädt neue
Temperaturen. War der Pi um 3 Uhr aus, wird der Lauf nach dem Start nachgeholt.
**Export** aller Daten unter Verwaltung oder direkt: `/api/export.json`, `/api/export.csv`
(Semikolon, Dezimalkomma, öffnet direkt in Excel).

Backup wiederherstellen:

```bash
sudo systemctl stop energiedashboard
cd ~/Energiedashboard/data
mv energie.db energie.db.kaputt && rm -f energie.db-wal energie.db-shm
cp backups/energie-2026-12-01.db energie.db
sudo systemctl start energiedashboard
```

## Betrieb

```bash
systemctl status energiedashboard               # läuft der Dienst?
journalctl -u energiedashboard -n 50            # Log
systemctl list-timers energiedashboard-tasks    # nächster Backup-/Wetterlauf
sudo systemctl start energiedashboard-tasks     # Backup + Wetter sofort

cd ~/Energiedashboard && export ENERGIE_DATA_DIR=$PWD/data
.venv/bin/flask --app energie status            # Datenbestand, letztes Backup, Wetter
.venv/bin/flask --app energie backup
.venv/bin/flask --app energie wetter-update
```

Die App läuft unter gunicorn (2 Worker) als normaler Benutzer. Beschreibbar ist für den Dienst
nur `data/`.

**Sicherheit:** Es gibt keine Anmeldung. Jeder im Heimnetz kann Werte eintragen und löschen.
Den Port daher nicht per Portweiterleitung ins Internet öffnen. Für den Zugriff von unterwegs
Tailscale verwenden (siehe oben).

## Entwicklung

Mit [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run flask --app energie run --debug --port 5001   # http://127.0.0.1:5001
uv run pytest
uv run ruff check . && uv run ruff format .
```

Ohne `ENERGIE_DATA_DIR` liegen die Daten in `./data/`. Icons neu erzeugen:
`uv run python scripts/generate_icons.py`.

```
energie/
├── __init__.py      create_app()
├── config.py        Pfade, Standardwerte (ENERGIE_DATA_DIR)
├── schema.sql, db.py  SQLite, Migrationen über PRAGMA user_version
├── repo.py          Lesen/Schreiben der Tabellen
├── modelle.py       Ablesung, Abrechnung, Tarif
├── zeit.py          Zeitzone Europe/Vienna, Speicherung in UTC
├── berechnung.py    Intervalle, Tagesreihe, Perioden, Plausibilitätsprüfung
├── gasmodell.py     Heizgradtage, Regression, Witterungsbereinigung
├── prognose.py      Hochrechnung, Kosten, Saldo
├── auswertung.py    setzt alles zur Dashboard-Antwort zusammen
├── wetter.py        Open-Meteo (Archiv, aktuelle Tage, Ortssuche)
├── validierung.py   Eingaben prüfen (Zahlen mit Komma/Tausenderpunkt, Datum …)
├── legacy.py        Import aus Version 1
├── backup.py, cli.py  flask backup | wetter-update | import-legacy | status
├── api.py, views.py   /api/…, Seiten, Manifest, /sw.js
├── templates/       base, eingabe, dashboard, verwaltung, sw.js
└── static/          css, js, Chart.js 4.6.3 und Barlow-Schrift lokal, Icons
deploy/              systemd-Units, install.sh (Pi), deploy.sh (Mac)
tests/               pytest
```

Eine neue Schema-Änderung kommt als weitere SQL-Datei in `db.MIGRATIONEN` (nur anhängen).
