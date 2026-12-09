from apispec import APISpec
from apispec.ext.marshmallow import MarshmallowPlugin
from apispec_webframeworks.flask import FlaskPlugin
from flask import current_app

from .schemas import LogowanieApiSchema, ZamowienieSchema

POZA_DOKUMENTACJA = {"api_v3.dokumentacja", "api_v3.openapi_json"}


def _odpowiedz_json(opis, schemat):
    return {
        "description": opis,
        "content": {
            "application/json": {
                "schema": {"$ref": f"#/components/schemas/{schemat}"},
            }
        },
    }


def zarejestruj_komponenty(spec):
    spec.components.security_scheme(
        "bearerAuth",
        {"type": "http", "scheme": "bearer"},
    )

    spec.components.schema("Zamowienie", schema=ZamowienieSchema)
    spec.components.schema("Logowanie", schema=LogowanieApiSchema)

    spec.components.schema(
        "Blad",
        {
            "type": "object",
            "required": ["blad", "kod"],
            "properties": {
                "blad": {"type": "string"},
                "kod": {"type": "integer"},
            },
        },
    )

    spec.components.schema(
        "BladWalidacji",
        {
            "type": "object",
            "required": ["blad", "kod", "pola"],
            "properties": {
                "blad": {"type": "string"},
                "kod": {"type": "integer"},
                "pola": {
                    "type": "object",
                    "additionalProperties": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        },
    )

    spec.components.schema(
        "Token",
        {
            "type": "object",
            "required": ["token", "typ", "wygasa_za_s"],
            "properties": {
                "token": {"type": "string"},
                "typ": {"type": "string", "example": "Bearer"},
                "wygasa_za_s": {"type": "integer"},
            },
        },
    )

    spec.components.schema(
        "StronaZamowien",
        {
            "type": "object",
            "required": ["dane", "strona", "na_strone", "razem", "stron"],
            "properties": {
                "dane": {
                    "type": "array",
                    "items": {"$ref": "#/components/schemas/Zamowienie"},
                },
                "strona": {"type": "integer"},
                "na_strone": {"type": "integer"},
                "razem": {"type": "integer"},
                "stron": {"type": "integer"},
            },
        },
    )

    spec.components.parameter(
        "IdZamowienia",
        "path",
        {
            "name": "id_zamowienia",
            "required": True,
            "schema": {"type": "integer", "minimum": 1},
            "description": "Identyfikator zamówienia",
        },
    )

    spec.components.response("BrakTokenu", _odpowiedz_json("Brak lub niepoprawny token", "Blad"))
    spec.components.response("BrakUprawnien", _odpowiedz_json("Brak uprawnień do tej operacji", "Blad"))
    spec.components.response("BrakNaglowka", _odpowiedz_json("Niepoprawny nagłówek lub dokument JSON", "Blad"))
    spec.components.response("NiepoprawneDane", _odpowiedz_json("Niepoprawne dane", "BladWalidacji"))


def zarejestruj_widoki(spec):
    for regula in current_app.url_map.iter_rules():
        if regula.endpoint.startswith("api_v3.") and regula.endpoint not in POZA_DOKUMENTACJA:
            widok = current_app.view_functions.get(regula.endpoint)
            if widok is not None and getattr(widok, "__doc__", None):
                spec.path(view=widok)


def zbuduj_specyfikacje():
    spec = APISpec(
        title="API zamówień v3",
        version="3.0.0",
        openapi_version="3.0.3",
        plugins=[FlaskPlugin(), MarshmallowPlugin()],
    )
    zarejestruj_komponenty(spec)
    zarejestruj_widoki(spec)
    return spec