from marshmallow import Schema, ValidationError, fields, validate, validates
from marshmallow import fields
from .services import dostepne_regiony

WYMAGANE_POLE = {"required": "Pole jest wymagane", "null": "Pole jest wymagane"}
WYMAGANA_LICZBA = {
    "required": "Pole jest wymagane",
    "null": "Pole jest wymagane",
    "invalid": "Wymagana liczba",
}
WYMAGANY_INT = {
    "required": "Pole jest wymagane",
    "null": "Pole jest wymagane",
    "invalid": "Wymagana liczba całkowita",
}


class ZamowienieSchema(Schema):
    error_messages = {"unknown": "Pole niedozwolone"}

    id = fields.Integer(dump_only=True)
    data = fields.Date(
        required=True,
        format="%Y-%m-%d",
        error_messages={
            **WYMAGANE_POLE,
            "invalid": "Wymagana data w formacie RRRR-MM-DD",
        },
    )
    region = fields.String(
        required=True,
        validate=validate.Regexp(r"^[A-Z]{2}$", error="Dwie wielkie litery"),
        error_messages={**WYMAGANE_POLE},
    )
    przychod = fields.Float(
        required=True,
        validate=validate.Range(min=0, error="Kwota nie może być ujemna"),
        error_messages=WYMAGANA_LICZBA,
    )
    koszt = fields.Float(
        required=True,
        validate=validate.Range(min=0, error="Kwota nie może być ujemna"),
        error_messages=WYMAGANA_LICZBA,
    )

    @validates("region")
    def sprawdz_region(self, wartosc, **kwargs):
        if wartosc not in dostepne_regiony():
            raise ValidationError("Nieznany region")


class ParametryZamowienSchema(Schema):
    error_messages = {"unknown": "Parametr niedozwolony"}

    strona = fields.Integer(
        load_default=1,
        validate=validate.Range(min=1, error="Co najmniej 1"),
        error_messages=WYMAGANY_INT,
    )
    na_strone = fields.Integer(
        load_default=10,
        validate=validate.Range(min=1, max=50, error="Zakres 1-50"),
        error_messages=WYMAGANY_INT,
    )
    rok = fields.Integer(
        validate=validate.Range(min=2020, max=2030, error="Zakres 2020-2030"),
        error_messages={"invalid": "Wymagana liczba całkowita"},
    )
    region = fields.String(
        validate=validate.Regexp(r"^[A-Z]{2}$", error="Dwie wielkie litery"),
    )
    sortuj = fields.String(
        load_default="-data",
        validate=validate.OneOf(
            ("data", "-data", "region", "-region", "przychod", "-przychod", "id", "-id"),
            error="Dozwolone: data, region, przychod, id (z minusem: malejąco)",
        ),
    )

class LogowanieApiSchema(Schema):
    error_messages = {"unknown": "Pole niedozwolone"}

    login = fields.String(required=True, error_messages=WYMAGANE_POLE)
    haslo = fields.String(required=True, error_messages=WYMAGANE_POLE)