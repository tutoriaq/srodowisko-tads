from functools import wraps

from flask import Blueprint, abort, current_app, g, jsonify, render_template, request, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from marshmallow import ValidationError
from werkzeug.exceptions import BadRequest

from .auth import zweryfikuj
from .extensions import db
from .models import Uzytkownik
from .openapi import zbuduj_specyfikacje
from .schemas import LogowanieApiSchema, ParametryZamowienSchema, ZamowienieSchema
from .services import dodaj_zamowienie, szukaj_zamowien, znajdz_zamowienie

api_v3_bp = Blueprint("api_v3", __name__)


def odpowiedz_bledu(kod, opis, **dodatkowe):
    odpowiedz = jsonify({"blad": opis, "kod": kod, **dodatkowe})
    odpowiedz.status_code = kod
    if kod == 401:
        odpowiedz.headers["WWW-Authenticate"] = "Bearer"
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


def dokument_json():
    if not request.is_json:
        abort(415, description="Wymagany nagłówek Content-Type: application/json")
    try:
        dane = request.get_json()
    except BadRequest:
        abort(400, description="Niepoprawny dokument JSON")
    if not isinstance(dane, dict):
        abort(400, description="Oczekiwano obiektu JSON")
    return dane


def serializator():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="api-token")


def _ma_ktorekolwiek_z_rol(uzytkownik, role):
    if hasattr(uzytkownik, "ma_role"):
        return any(uzytkownik.ma_role(r) for r in role)
    return getattr(uzytkownik, "rola", None) in role


def wymaga_tokenu(*role):
    def dekorator(widok):
        @wraps(widok)
        def opakowany(*args, **kwargs):
            naglowek = request.headers.get("Authorization", "")
            schemat, spacja, token_wartosc = naglowek.partition(" ")
            if schemat.lower() != "bearer" or not spacja or not token_wartosc:
                return odpowiedz_bledu(401, "Wymagany nagłówek Authorization: Bearer <token>")

            try:
                dane = serializator().loads(
                    token_wartosc,
                    max_age=current_app.config["API_TOKEN_WAZNOSC_S"],
                )
            except SignatureExpired:
                return odpowiedz_bledu(401, "Token wygasł")
            except BadSignature:
                return odpowiedz_bledu(401, "Nieprawidłowy token")

            if not isinstance(dane, dict) or "id" not in dane:
                return odpowiedz_bledu(401, "Nieprawidłowy token")

            uzytkownik = db.session.get(Uzytkownik, dane["id"])
            if uzytkownik is None or not uzytkownik.is_active:
                return odpowiedz_bledu(401, "Nieprawidłowy token")

            if role and not _ma_ktorekolwiek_z_rol(uzytkownik, role):
                return odpowiedz_bledu(403, "Brak uprawnień do tej operacji")

            g.uzytkownik = uzytkownik
            return widok(*args, **kwargs)

        return opakowany

    return dekorator


@api_v3_bp.post("/token")
def token():
    """Wydanie tokenu
    ---
    post:
      tags: [Uwierzytelnianie]
      summary: Wydanie tokenu
      security: []
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: "#/components/schemas/Logowanie"
      responses:
        "200":
          description: Wydany token dostępu
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Token"
        "401":
          $ref: "#/components/responses/BrakTokenu"
        "415":
          $ref: "#/components/responses/BrakNaglowka"
        "422":
          $ref: "#/components/responses/NiepoprawneDane"
    """
    dane = wczytaj(LogowanieApiSchema(), dokument_json())
    zapytanie = db.select(Uzytkownik).where(Uzytkownik.login == dane["login"])
    uzytkownik = db.session.scalar(zapytanie)
    if uzytkownik is None or not (zweryfikuj(uzytkownik, dane["haslo"]) and uzytkownik.is_active):
        return odpowiedz_bledu(401, "Nieprawidłowy login albo hasło")

    waznosc = current_app.config["API_TOKEN_WAZNOSC_S"]
    return jsonify(
        {
            "token": serializator().dumps({"id": uzytkownik.id}),
            "typ": "Bearer",
            "wygasa_za_s": waznosc,
        }
    )


@api_v3_bp.get("/zamowienia")
@wymaga_tokenu()
def lista_zamowien():
    """Lista zamówień
    ---
    get:
      tags: [Zamówienia]
      summary: Lista zamówień
      security:
        - bearerAuth: []
      parameters:
        - in: query
          schema: ParametryZamowienSchema
      responses:
        "200":
          description: Strona zamówień
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/StronaZamowien"
        "401":
          $ref: "#/components/responses/BrakTokenu"
        "422":
          $ref: "#/components/responses/NiepoprawneDane"
    """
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
@wymaga_tokenu()
def pobierz_zamowienie(id_zamowienia):
    """Szczegóły zamówienia
    ---
    get:
      tags: [Zamówienia]
      summary: Odczyt pojedynczego zamówienia
      security:
        - bearerAuth: []
      parameters:
        - IdZamowienia
      responses:
        "200":
          description: Dokument zamówienia
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Zamowienie"
        "401":
          $ref: "#/components/responses/BrakTokenu"
        "404":
          description: Nie znaleziono zamówienia
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Blad"
    """
    zamowienie = znajdz_zamowienie(id_zamowienia)
    if zamowienie is None:
        return odpowiedz_bledu(404, "Nie znaleziono zamówienia")
    return jsonify(ZamowienieSchema().dump(zamowienie))

@api_v3_bp.post("/zamowienia")
@wymaga_tokenu("analityk", "kierownik")
def utworz_zamowienie():
    """Utworzenie zamówienia
    ---
    post:
      tags: [Zamówienia]
      summary: Zapis nowego zamówienia
      security:
        - bearerAuth: []
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: "#/components/schemas/Zamowienie"
      responses:
        "201":
          description: Utworzono zamówienie
          headers:
            Location:
              description: Adres nowego zasobu
              schema:
                type: string
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Zamowienie"
        "400":
          $ref: "#/components/responses/BrakNaglowka"
        "401":
          $ref: "#/components/responses/BrakTokenu"
        "403":
          $ref: "#/components/responses/BrakUprawnien"
        "415":
          $ref: "#/components/responses/BrakNaglowka"
        "422":
          $ref: "#/components/responses/NiepoprawneDane"
    """
    dane = wczytaj(ZamowienieSchema(), dokument_json())
    zamowienie = dodaj_zamowienie(**dane)
    odpowiedz = jsonify(ZamowienieSchema().dump(zamowienie))
    odpowiedz.status_code = 201
    odpowiedz.headers["Location"] = url_for(
        "api_v3.pobierz_zamowienie",
        id_zamowienia=zamowienie.id,
    )
    return odpowiedz


@api_v3_bp.get("/openapi.json")
def openapi_json():
    return jsonify(zbuduj_specyfikacje().to_dict())


@api_v3_bp.get("/docs")
def dokumentacja():
    return render_template(
        "api/docs.html",
        openapi_url=url_for("api_v3.openapi_json"),
    )