"""HTML-Seiten, Web-App-Manifest und Service Worker (mit Root-Scope)."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, make_response, render_template

bp = Blueprint("views", __name__)

MANIFEST = {
    "name": "Energiedashboard",
    "short_name": "Energie",
    "description": "Strom- und Gasverbrauch erfassen und auswerten",
    "lang": "de-AT",
    "start_url": "/eingabe",
    "scope": "/",
    "display": "standalone",
    "background_color": "#f4f2ee",
    "theme_color": "#1f2a37",
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {
            "src": "/static/icons/icon-maskable-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
}

# App-Shell, die der Service Worker vorab cached
SHELL_DATEIEN = [
    "css/app.css",
    "js/app.js",
    "js/eingabe.js",
    "js/dashboard.js",
    "js/verwaltung.js",
    "vendor/chart.umd.min.js",
    "icons/icon-192.png",
]
# Schriften werden aus dem CSS ohne Versions-Parameter geladen
SCHRIFTEN = [
    "barlow-latin-400-normal.woff2",
    "barlow-latin-500-normal.woff2",
    "barlow-latin-600-normal.woff2",
    "barlow-condensed-latin-500-normal.woff2",
    "barlow-condensed-latin-600-normal.woff2",
]


@bp.get("/")
def dashboard():
    return render_template("dashboard.html", seite="dashboard")


@bp.get("/eingabe")
def eingabe():
    return render_template("eingabe.html", seite="eingabe")


@bp.get("/verwaltung")
def verwaltung():
    return render_template("verwaltung.html", seite="verwaltung")


@bp.get("/manifest.webmanifest")
@bp.get("/manifest.json")  # Pfad der Version 1 – bereits installierte Apps
def manifest():
    antwort = jsonify(MANIFEST)
    antwort.mimetype = "application/manifest+json"
    return antwort


@bp.get("/sw.js")
def service_worker():
    v = current_app.config["ASSET_VERSION"]
    antwort = make_response(
        render_template(
            "sw.js",
            version=v,
            shell=["/", "/eingabe", "/verwaltung"]
            + [f"/static/{datei}?v={v}" for datei in SHELL_DATEIEN]
            + [f"/static/fonts/{datei}" for datei in SCHRIFTEN],
        )
    )
    antwort.mimetype = "application/javascript"
    antwort.headers["Cache-Control"] = "no-cache"
    antwort.headers["Service-Worker-Allowed"] = "/"
    return antwort
