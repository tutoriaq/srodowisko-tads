from flask import Blueprint, abort, jsonify, request
from marshmallow import ValidationError

from .schemas import ParametryZamowienSchema, ZamowienieSchema
from .services import szukaj_zamowien, znajdz_zamowienie

api_v3_bp = Blueprint("api_v3", __name__)


def odpowiedz_bledu(kod, opis, **dodatkowe):
    odpowiedz = jsonify({"blad": opis, "kod": kod, **dodatkowe})
    odpowiedz.status_code = kod
    return odpowiedz


@api_v3_bp.errorhandler(422)
def blad_walidacji(blad):
    opis = blad.description
    if isinstance(opis, dict) and "pola" in opis:
        return odpowiedz_bledu(422, "Niepoprawne dane", pola=opis["pola"])
    return odpowiedz_bledu(422, opis)


def wczytaj(schemat, dane):
    try:
        return schemat.load(dane)
    except ValidationError as blad:
        abort(422, description={"pola": blad.messages})


@api_v3_bp.get("/zamowienia")
def lista_zamowien():
    parametry = wczytaj(ParametryZamowienSchema(), request.args.to_dict())
    zamowienia, razem = szukaj_zamowien(
        region=parametry.get("region"),
        rok=parametry.get("rok"),
        sortuj=parametry["sortuj"],
        strona=parametry["strona"],
        na_strone=parametry["na_strone"],
    )
    strona = parametry["strona"]
    na_strone = parametry["na_strone"]
    stron = -(-razem // na_strone) if razem > 0 else 0

    return jsonify(
        {
            "dane": ZamowienieSchema(many=True).dump(zamowienia),
            "strona": strona,
            "na_strone": na_strone,
            "razem": razem,
            "stron": stron,
        }
    )


@api_v3_bp.get("/zamowienia/<int:id_zamowienia>")
def pobierz_zamowienie(id_zamowienia):
    zamowienie = znajdz_zamowienie(id_zamowienia)
    if zamowienie is None:
        return odpowiedz_bledu(404, "Nie znaleziono zamówienia")
    return jsonify(ZamowienieSchema().dump(zamowienie))