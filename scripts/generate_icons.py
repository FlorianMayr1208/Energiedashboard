#!/usr/bin/env python3
"""Erzeugt die PWA-Icons nach energie/static/icons/.

    uv run python scripts/generate_icons.py

- icon-192.png / icon-512.png   abgerundetes Quadrat (purpose "any")
- icon-maskable-512.png         vollflächig, Motiv in der sicheren Zone (purpose "maskable")
- apple-touch-icon.png          180×180, ohne Transparenz (iOS rundet selbst)
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ZIEL = Path(__file__).resolve().parent.parent / "energie" / "static" / "icons"
GRUND = "#1b2430"  # Tinte – wie theme_color
BLITZ = "#f5b82e"
RING = "#2c3a4c"
SUPERSAMPLING = 4

# Blitz als einfaches, nicht selbstschneidendes Polygon (Einheitsquadrat)
BLITZ_FORM = [(0.60, 0.00), (0.15, 0.58), (0.46, 0.58), (0.38, 1.00), (0.85, 0.40), (0.54, 0.40)]


def zeichne(groesse: int, motiv_anteil: float, rund: bool, transparent: bool) -> Image.Image:
    s = groesse * SUPERSAMPLING
    bild = Image.new("RGBA", (s, s), (0, 0, 0, 0) if transparent else GRUND)
    d = ImageDraw.Draw(bild)
    if rund:
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=GRUND)

    # dezenter Zählerring
    ring = s * motiv_anteil / 2
    mitte = s / 2
    d.ellipse(
        [mitte - ring, mitte - ring, mitte + ring, mitte + ring],
        outline=RING,
        width=max(1, int(s * 0.035)),
    )

    # Blitz, etwas schmaler als hoch, mittig im Ring
    hoehe = s * motiv_anteil * 0.68
    breite = hoehe * 0.62
    x0, y0 = mitte - breite / 2, mitte - hoehe / 2
    d.polygon([(x0 + x * breite, y0 + y * hoehe) for x, y in BLITZ_FORM], fill=BLITZ)
    return bild.resize((groesse, groesse), Image.LANCZOS)


def main() -> None:
    ZIEL.mkdir(parents=True, exist_ok=True)
    dateien = {
        "icon-192.png": zeichne(192, 0.74, rund=True, transparent=True),
        "icon-512.png": zeichne(512, 0.74, rund=True, transparent=True),
        # sichere Zone für maskable: Kreis mit 80 % Durchmesser
        "icon-maskable-512.png": zeichne(512, 0.56, rund=False, transparent=False),
        "apple-touch-icon.png": zeichne(180, 0.70, rund=False, transparent=False).convert("RGB"),
    }
    for name, bild in dateien.items():
        bild.save(ZIEL / name, "PNG", optimize=True)
        print(f"✓ {name} ({bild.width}×{bild.height})")


if __name__ == "__main__":
    main()
