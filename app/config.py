import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SCIEZKA_DANYCH = BASE_DIR / "dane" / "zamowienia.csv"
    DEBUG = False
    WTF_I18N_ENABLED = False
    MAX_CONTENT_LENGTH = 1024 * 1024
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///panel.db")
    SQLALCHEMY_ECHO = False
    API_TOKEN_WAZNOSC_S = 3600


class RozwojowaConfig(Config):
    DEBUG = True


class ProdukcyjnaConfig(Config):
    DEBUG = False


KONFIGURACJE = {
    "rozwojowa": RozwojowaConfig,
    "produkcyjna": ProdukcyjnaConfig,
}
