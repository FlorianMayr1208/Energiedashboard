from __future__ import annotations

from pathlib import Path

import pytest


@pytest.mark.parametrize("pfad", ["/", "/eingabe", "/verwaltung"])
def test_seiten_mit_manifest_und_service_worker(client, pfad):
    r = client.get(pfad)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'rel="manifest" href="/manifest.webmanifest"' in html
    assert 'rel="apple-touch-icon"' in html
    assert "/static/js/app.js?v=" in html
    assert "cdn.jsdelivr" not in html  # keine CDN-Abhängigkeit mehr


def test_service_worker_mit_root_scope(app, client):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert r.mimetype == "application/javascript"
    assert r.headers["Service-Worker-Allowed"] == "/"
    assert r.headers["Cache-Control"] == "no-cache"
    text = r.get_data(as_text=True)
    assert f"energie-{app.config['ASSET_VERSION']}" in text
    assert "/static/vendor/chart.umd.min.js?v=" in text


def test_shell_dateien_existieren(client):
    from energie.views import MANIFEST, SHELL_DATEIEN

    for datei in SHELL_DATEIEN:
        assert client.get(f"/static/{datei}").status_code == 200, datei
    for icon in MANIFEST["icons"]:
        assert client.get(icon["src"]).status_code == 200, icon["src"]


def test_manifest_neu_und_alter_pfad(client):
    for pfad in ("/manifest.webmanifest", "/manifest.json"):
        r = client.get(pfad)
        assert r.mimetype == "application/manifest+json"
        m = r.get_json()
        assert m["start_url"] == "/eingabe" and m["scope"] == "/"
        assert any(i.get("purpose") == "maskable" for i in m["icons"])


def test_alter_service_worker_wird_abgeschaltet(client):
    r = client.get("/static/sw.js")
    assert r.status_code == 200 and b"unregister" in r.data


def test_service_worker_cached_alle_schriften(client, app):
    from energie.views import SCHRIFTEN

    text = client.get("/sw.js").get_data(as_text=True)
    css = (Path(app.root_path) / "static/css/app.css").read_text()
    for datei in SCHRIFTEN:
        assert f"/static/fonts/{datei}" in text
        assert datei in css
        assert (Path(app.root_path) / "static/fonts" / datei).exists()
