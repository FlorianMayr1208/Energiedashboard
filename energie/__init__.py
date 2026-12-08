"""Energiedashboard – Strom- und Gasverbrauch erfassen, auswerten und hochrechnen."""

from __future__ import annotations

import hashlib
from pathlib import Path

from flask import Flask

__version__ = "2.0.0"


def _asset_version(static_dir: Path) -> str:
    """Kurzer Hash über alle statischen Dateien – ändert sich bei jedem Update (Cache-Busting)."""
    h = hashlib.sha256(__version__.encode())
    for pfad in sorted(static_dir.rglob("*")):
        if pfad.is_file():
            h.update(str(pfad.relative_to(static_dir)).encode())
            h.update(pfad.read_bytes())
    return h.hexdigest()[:10]


def create_app(test_config: dict | None = None) -> Flask:
    from . import api, cli, db, views
    from .config import standard_config

    app = Flask(__name__)
    app.config.update(standard_config())
    if test_config:
        app.config.update(test_config)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    Path(app.config["DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    app.config["ASSET_VERSION"] = _asset_version(Path(app.static_folder))

    @app.context_processor
    def _vorlagen_variablen() -> dict:
        return {"asset_version": app.config["ASSET_VERSION"], "app_version": __version__}

    db.init_app(app)
    app.register_blueprint(api.bp)
    app.register_blueprint(views.bp)
    cli.register(app)
    return app
