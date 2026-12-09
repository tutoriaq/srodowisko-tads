import logging
import time
from datetime import date

from flask import Flask, app, g
from flask_wtf.csrf import CSRFProtect

from app import models  # noqa: F401 - wymagane, aby Flask-Migrate widział tabele
from app.auth import auth_bp
from app.commands import zarejestruj_polecenia
from app.config import KONFIGURACJE
from app.converters import RegionConverter
from app.errors import zarejestruj_obsluge_bledow
from app.extensions import db, login_manager, migrate
from app.filters import zarejestruj_filtry
from app.services import dostepne_regiony
from .api_v3 import api_v3_bp

csrf = CSRFProtect()


def create_app(nazwa_konfiguracji="rozwojowa"):
    app = Flask(__name__)
    app.config.from_object(KONFIGURACJE[nazwa_konfiguracji])

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    login_manager.init_app(app)
    app.logger.setLevel(logging.INFO)

    # 1. Rejestracja konwertera (PRZED register_blueprint)
    app.url_map.converters["region"] = RegionConverter

    # 2. Procedury cyklu żądania (X-Czas-Ms)
    @app.before_request
    def start_timer():
        g.start_time = time.perf_counter()

    @app.after_request
    def add_time_header(response):
        if hasattr(g, "start_time"):
            elapsed_ms = (time.perf_counter() - g.start_time) * 1000
            response.headers["X-Czas-Ms"] = f"{elapsed_ms:.2f}"
        return response

    # 3. Filtry własne i procesor kontekstu
    zarejestruj_filtry(app)

    @app.context_processor
    def dane_wspolne():
        return {
            "regiony": dostepne_regiony(),
            "rok_biezacy": date.today().year,
        }

    # 4. Rejestracja wspólnej obsługi błędów
    zarejestruj_obsluge_bledow(app)

    # 5. Inicjalizacja CSRF oraz rejestracja blueprintów
    csrf.init_app(app)

    from app.routes_api import api_bp
    from app.routes_panel import panel_bp

    app.register_blueprint(panel_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(api_bp, url_prefix="/api/v2", name="api_v2")

    app.json.ensure_ascii = False
    app.register_blueprint(api_v3_bp, url_prefix="/api/v3")
    csrf.exempt(api_v3_bp)

    zarejestruj_polecenia(app)

    return app