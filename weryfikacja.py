"""Weryfikacja rezultatów ćwiczeń 8 (API REST i dokumentacja interfejsu).

Plik należy umieścić w katalogu projektu srodowisko-tads (obok katalogu app/)
i uruchamiać przy aktywnym środowisku wirtualnym:

    python weryfikacja.py

Skrypt pracuje na własnej, tymczasowej bazie SQLite: sam stosuje migracje z katalogu
migrations/, tworzy konta testowe (czytelnik, dwóch analityków, kierownik, konto nieaktywne),
wczytuje zamówienia z pliku CSV i dwa zamówienia z roku 2025, a po zakończeniu usuwa plik bazy. Plik instance/panel.db oraz pliki projektu nie są zmieniane.
Można go uruchamiać po każdym zadaniu — liczba sprawdzeń zgodnych powinna rosnąć.
Nazwy w raporcie zapisano bez znaków diakrytycznych, aby były czytelne w każdej konsoli.
"""

import contextlib
import importlib
import logging
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

KORZEN = Path(__file__).resolve().parent
sys.path.insert(0, str(KORZEN))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

try:  # odpowiednik wczytywania pliku .env przez polecenie flask
    from dotenv import load_dotenv

    load_dotenv(KORZEN / ".env")
except ImportError:
    pass

KATALOG_TYMCZASOWY = tempfile.mkdtemp(prefix="weryfikacja_")
PLIK_BAZY = os.path.join(KATALOG_TYMCZASOWY, "test.db").replace("\\", "/")
os.environ["DATABASE_URL"] = "sqlite:///" + PLIK_BAZY
os.environ.setdefault("SECRET_KEY", "klucz-weryfikacji-cwiczen-8")   # gdy brak pliku .env

HASLA = {"anna": "haslo-anny-123", "jan": "haslo-jana-5555", "ewa": "haslo-ewy-7890", "marek": "haslo-marka-456",
         "nieaktywny": "haslo-nieaktywne-1"}
ROLE = {"anna": "analityk", "jan": "analityk", "ewa": "czytelnik", "marek": "kierownik", "nieaktywny": "analityk"}
KOMUNIKAT_LOGOWANIA = "Nieprawidłowy login albo hasło"
BRAK_TOKENU = "Wymagany nagłówek Authorization: Bearer <token>"
POLA = {"id", "data", "region", "przychod", "koszt"}


class Brak(Exception):
    """Brak elementu wymaganego przez sprawdzenie; komunikat trafia do raportu."""


STAN = {"aplikacja": None, "uklad": None, "migracje": None, "konta": None, "klienci": {}, "tokeny": {}}
SPRAWDZENIA = []


def sprawdzenie(zadanie, opis):
    def dekorator(funkcja):
        SPRAWDZENIA.append((zadanie, opis, funkcja))
        return funkcja

    return dekorator


# ---------------------------------------------------------------- narzędzia

@contextlib.contextmanager
def cisza():
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(logging.NOTSET)


def zaladuj_aplikacje():
    try:
        modul = importlib.import_module("app")
    except Exception as blad:  # noqa: BLE001 — raport ma wskazać każdą przyczynę
        return None, f"import app: {type(blad).__name__}: {blad}"
    if not hasattr(modul, "create_app"):
        return None, "pakiet app nie zawiera funkcji create_app"
    try:
        return modul.create_app(), "pakiet app z funkcja create_app"
    except Exception as blad:  # noqa: BLE001
        return None, f"create_app(): {type(blad).__name__}: {blad}"


def wymagana_aplikacja():
    if STAN["aplikacja"] is None:
        raise Brak(f"aplikacja niedostepna: {STAN['uklad']}")


def zastosuj_migracje():
    if STAN["aplikacja"] is None:
        STAN["migracje"] = "aplikacja niedostepna"
        return
    katalog = KORZEN / "migrations"
    if not (katalog / "versions").is_dir() or not list((katalog / "versions").glob("*.py")):
        STAN["migracje"] = "brak migracji w katalogu migrations/versions"
        return
    try:
        from flask_migrate import upgrade

        with cisza(), STAN["aplikacja"].app_context():
            upgrade(directory=str(katalog))
        STAN["migracje"] = "ok"
    except Exception as blad:  # noqa: BLE001
        STAN["migracje"] = f"{type(blad).__name__}: {str(blad).splitlines()[0] if str(blad) else ''}"[:90]


def baza_gotowa():
    wymagana_aplikacja()
    if STAN["migracje"] != "ok":
        raise Brak("migracje nie zostaly zastosowane: " + str(STAN["migracje"]))


def w_kontekscie(funkcja, *args, **kwargs):
    baza_gotowa()
    with STAN["aplikacja"].app_context():
        return funkcja(*args, **kwargs)


def modele():
    if not (KORZEN / "app" / "models.py").is_file():
        raise Brak("brak pliku app/models.py")
    return importlib.import_module("app.models")


def uzytkownik_klasa():
    klasa = getattr(modele(), "Uzytkownik", None)
    if klasa is None:
        raise Brak("brak klasy Uzytkownik w app/models.py")
    return klasa


def baza():
    wymagana_aplikacja()
    if not (KORZEN / "app" / "extensions.py").is_file():
        raise Brak("brak pliku app/extensions.py")
    return importlib.import_module("app.extensions").db


def sql(zapytanie):
    from sqlalchemy import text

    return baza().session.execute(text(zapytanie))


def uslugi():
    wymagana_aplikacja()
    return importlib.import_module("app.services")


def konta():
    """Tworzy konta testowe przez model studenta (ustaw_haslo); wykonywane jednokrotnie."""
    if STAN["konta"] is None:
        baza_gotowa()
        U = uzytkownik_klasa()
        db = baza()

        def utworz():
            for login, haslo in HASLA.items():
                u = U(login=login, rola=ROLE[login])
                u.ustaw_haslo(haslo)
                if login == "nieaktywny":
                    u.aktywne = False
                db.session.add(u)
            db.session.commit()
            return {u.login: u.id for u in db.session.scalars(db.select(U))}

        STAN["konta"] = w_kontekscie(utworz)
    return STAN["konta"]


def dane_poczatkowe():
    """Zbiór z pliku CSV (8 zamówień z 2026 r.) oraz dwa zamówienia z 2025 r.: razem 10."""
    baza_gotowa()
    if w_kontekscie(lambda: sql("SELECT COUNT(*) FROM zamowienie").scalar()) == 0:
        with STAN["aplikacja"].app_context():
            with open(STAN["aplikacja"].config["SCIEZKA_DANYCH"], "rb") as plik:
                uslugi().wczytaj_zbior(plik)
            sql("INSERT INTO zamowienie (data, region, przychod, koszt) VALUES "
                "('2025-06-10', 'PL', 5000, 4000), ('2025-11-20', 'DE', 8000, 6000)")
            baza().session.commit()


def tresc(odp):
    return odp.get_data(as_text=True)


def token(klient, adres):
    m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', tresc(klient.get(adres)))
    return m.group(1) if m else ""


def zaloguj(klient, login, haslo, zapamietaj=False, nastepny=None):
    adres = "/logowanie" + (f"?next={nastepny}" if nastepny is not None else "")
    dane = {"login": login, "haslo": haslo, "csrf_token": token(klient, adres)}
    if zapamietaj:
        dane["zapamietaj"] = "y"
    return klient.post(adres, data=dane)


def klient_goscia():
    wymagana_aplikacja()
    return STAN["aplikacja"].test_client()


def klient_dla(login):
    """Zalogowany klient testowy (jedna sesja na konto, zapamiętywana)."""
    konta()
    dane_poczatkowe()
    if login not in STAN["klienci"]:
        k = klient_goscia()
        odp = zaloguj(k, login, HASLA[login])
        if odp.status_code != 303:
            raise Brak(f"logowanie konta {login} nie powiodlo sie (kod {odp.status_code})")
        STAN["klienci"][login] = k
    return STAN["klienci"][login]


def lokalizacja(odp):
    return (odp.headers.get("Location") or "").replace("http://localhost", "")


def liczba(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def schematy():
    if not (KORZEN / "app" / "schemas.py").is_file():
        raise Brak("brak pliku app/schemas.py")
    return importlib.import_module("app.schemas")


def klasa_schematu(nazwa):
    from marshmallow import Schema

    klasa = getattr(schematy(), nazwa, None)
    if klasa is None or not (isinstance(klasa, type) and issubclass(klasa, Schema)):
        raise Brak(f"brak schematu {nazwa} w app/schemas.py")
    return klasa


def bledy_schematu(nazwa, dane, **opcje):
    """Wczytuje dane schematem i zwraca słownik błędów (pusty słownik oznacza dane poprawne)."""
    from marshmallow import ValidationError

    dane_poczatkowe()          # reguła regionu odpytuje bazę, więc zamówienia muszą być wczytane

    def proba():
        try:
            schemat = klasa_schematu(nazwa)(**opcje)
            schemat.load(dane)
        except ValidationError as blad:
            return blad.messages
        return {}

    return w_kontekscie(proba)


def token_api(login):
    """Token wydany przez POST /api/v3/token albo None, gdy punktu końcowego jeszcze nie ma."""
    konta()
    dane_poczatkowe()
    if login not in STAN["tokeny"]:
        odp = klient_goscia().post("/api/v3/token", json={"login": login, "haslo": HASLA[login]})
        wynik = odp.get_json(silent=True) if odp.status_code == 200 else None
        STAN["tokeny"][login] = wynik.get("token") if isinstance(wynik, dict) else None
        STAN["token_kod"] = odp.status_code
    return STAN["tokeny"][login]


def zadanie(metoda, adres, login="anna", naglowki=None, **opcje):
    """Wywołanie bez tokenu; po kodzie 401 ponowione z tokenem konta (stan po zadaniu 3)."""
    dane_poczatkowe()
    odp = klient_goscia().open(adres, method=metoda, headers=naglowki or {}, **opcje)
    if odp.status_code == 401 and naglowki is None:
        t = token_api(login)
        if t:
            odp = klient_goscia().open(adres, method=metoda, headers={"Authorization": "Bearer " + t}, **opcje)
        else:
            raise Brak(f"401; POST /token dal kod {STAN.get('token_kod')}")
    return odp


def dokument(odp, kod=None):
    if kod is not None and odp.status_code != kod:
        raise Brak(f"kod {odp.status_code} zamiast {kod}")
    wynik = odp.get_json(silent=True)
    if wynik is None:
        raise Brak(f"odpowiedz nie jest dokumentem JSON (kod {odp.status_code})")
    return wynik


def lista(**parametry):
    adres = "/api/v3/zamowienia" + ("?" + "&".join(f"{k}={v}" for k, v in parametry.items()) if parametry else "")
    return dokument(zadanie("GET", adres), 200)


def liczba_zamowien():
    return w_kontekscie(lambda: sql("SELECT COUNT(*) FROM zamowienie").scalar())


def poprawny_dokument(**zmiany):
    dane = {"data": "2026-04-02", "region": "PL", "przychod": 1000.5, "koszt": 800}
    dane.update(zmiany)
    return dane


def wyslij(dane, login="anna", **opcje):
    return zadanie("POST", "/api/v3/zamowienia", login=login, json=dane, **opcje)


def blad_jednolity(odp, kod, opis=None):
    """Treść błędu ma dokładnie klucze blad i kod (w 422 także pola)."""
    d = dokument(odp, kod)
    klucze = {"blad", "kod"} | ({"pola"} if kod == 422 else set())
    zgodne = set(d) == klucze and d["kod"] == kod and isinstance(d["blad"], str) and (opis is None or d["blad"] == opis)
    return zgodne, (d.get("blad") if isinstance(d, dict) else d)


def nowe_konto(login, rola):
    U = uzytkownik_klasa()

    def utworz():
        u = U(login=login, rola=rola)
        u.ustaw_haslo("haslo-tymczasowe-12")
        baza().session.add(u)
        baza().session.commit()
        return u.id

    HASLA[login] = "haslo-tymczasowe-12"
    return w_kontekscie(utworz)


# ------------------------------------------------------------------ zadanie 1

@sprawdzenie(1, "marshmallow 4 zainstalowany, wpis w requirements.txt")
def _():
    from importlib import metadata

    try:
        wersja = metadata.version("marshmallow")
    except metadata.PackageNotFoundError:
        return False, "brak pakietu marshmallow w srodowisku"
    wpis = "marshmallow" in (KORZEN / "requirements.txt").read_text(encoding="utf-8").lower()
    return wersja.startswith("4.") and wpis, wersja if wpis else "brak wpisu w requirements.txt"


@sprawdzenie(1, "ZamowienieSchema: pola data, region, przychod, koszt oraz id tylko do odczytu")
def _():
    schemat = klasa_schematu("ZamowienieSchema")()
    pola = set(schemat.fields)
    return pola == POLA and schemat.fields["id"].dump_only, sorted(pola)


@sprawdzenie(1, "Poprawny dokument: data jako date, kwoty jako liczby")
def _():
    from marshmallow import ValidationError

    dane_poczatkowe()

    def proba():
        try:
            return klasa_schematu("ZamowienieSchema")().load(poprawny_dokument())
        except ValidationError as blad:
            return blad.messages

    wynik = w_kontekscie(proba)
    zgodne = (isinstance(wynik, dict) and wynik.get("data") == date(2026, 4, 2) and wynik.get("region") == "PL"
              and float(wynik.get("przychod", -1)) == 1000.5 and float(wynik.get("koszt", -1)) == 800)
    return zgodne, wynik


@sprawdzenie(1, "Niepoprawne dane: komunikaty po polsku, wszystkie pola naraz")
def _():
    wynik = bledy_schematu("ZamowienieSchema", {"data": "2026-13-01", "region": "pl", "przychod": "abc", "koszt": -5})
    oczekiwane = {"data": ["Wymagana data w formacie RRRR-MM-DD"], "region": ["Dwie wielkie litery"],
                  "przychod": ["Wymagana liczba"], "koszt": ["Kwota nie może być ujemna"]}
    return wynik == oczekiwane, wynik


@sprawdzenie(1, "Brak pol: Pole jest wymagane dla kazdego z czterech pol")
def _():
    wynik = bledy_schematu("ZamowienieSchema", {})
    return wynik == {p: ["Pole jest wymagane"] for p in ("data", "region", "przychod", "koszt")}, wynik


@sprawdzenie(1, "Pole spoza schematu i pole id sa odrzucane: Pole niedozwolone")
def _():
    wynik = bledy_schematu("ZamowienieSchema", poprawny_dokument(x=1, id=5))
    return wynik == {"x": ["Pole niedozwolone"], "id": ["Pole niedozwolone"]}, wynik


@sprawdzenie(1, "Region spoza zamowien: Nieznany region (regula zalezna od bazy)")
def _():
    dane_poczatkowe()
    nieznany = bledy_schematu("ZamowienieSchema", poprawny_dokument(region="XX"))
    znany = bledy_schematu("ZamowienieSchema", poprawny_dokument(region="CZ"))
    return nieznany == {"region": ["Nieznany region"]} and znany == {}, (nieznany, znany)


@sprawdzenie(1, "ParametryZamowienSchema: wartosci domyslne strona 1, na_strone 10, sortuj -data")
def _():
    def proba():
        return klasa_schematu("ParametryZamowienSchema")().load({})

    wynik = w_kontekscie(proba)
    return wynik == {"strona": 1, "na_strone": 10, "sortuj": "-data"}, wynik


@sprawdzenie(1, "Lista zamowien: dokument { dane, strona, ... }, element z polami id, data, kwoty")
def _():
    d = lista()
    zgodne = (set(d) == {"dane", "strona", "na_strone", "razem", "stron"} and d["strona"] == 1
              and d["na_strone"] == 10 and d["razem"] == 10 and d["stron"] == 1 and len(d["dane"]) == 10)
    e = d["dane"][0]
    element = (set(e) == POLA and isinstance(e["data"], str) and bool(re.fullmatch(r"\d{4}-\d\d-\d\d", e["data"]))
               and liczba(e["przychod"]) and liczba(e["koszt"]) and isinstance(e["id"], int))
    return zgodne and element, {k: v for k, v in d.items() if k != "dane"}


@sprawdzenie(1, "Domyslne sortowanie: od najnowszej daty")
def _():
    daty = [z["data"] for z in lista()["dane"]]
    return daty == sorted(daty, reverse=True) and daty[0] == "2026-03-11", daty[:2]


@sprawdzenie(1, "Filtry region i rok oraz ich polaczenie")
def _():
    pl, r2025, de26 = lista(region="PL"), lista(rok=2025), lista(region="DE", rok=2026)
    zgodne = (pl["razem"] == 4 and {z["region"] for z in pl["dane"]} == {"PL"} and r2025["razem"] == 2
              and all(z["data"].startswith("2025") for z in r2025["dane"]) and de26["razem"] == 3)
    return zgodne, (pl["razem"], r2025["razem"], de26["razem"])


@sprawdzenie(1, "Sortowanie: przychod rosnaco i malejaco, region")
def _():
    rosnaco = [z["przychod"] for z in lista(sortuj="przychod")["dane"]]
    malejaco = [z["przychod"] for z in lista(sortuj="-przychod")["dane"]]
    regiony = [z["region"] for z in lista(sortuj="region")["dane"]]
    zgodne = rosnaco == sorted(rosnaco) and malejaco == sorted(malejaco, reverse=True) and regiony == sorted(regiony)
    return zgodne and rosnaco[0] == 5000 and malejaco[0] == 21100, (rosnaco[0], malejaco[0])


@sprawdzenie(1, "Strony: na_strone=3 daje 4 strony (3+3+3+1), bez powtorzen; strona 9 jest pusta")
def _():
    strony = [lista(na_strone=3, strona=n) for n in (1, 2, 3, 4)]
    id_ = [z["id"] for s in strony for z in s["dane"]]
    poza = lista(na_strone=3, strona=9)
    zgodne = ([len(s["dane"]) for s in strony] == [3, 3, 3, 1] and all(s["razem"] == 10 and s["stron"] == 4 for s in strony)
              and len(set(id_)) == 10 and strony[1]["strona"] == 2 and strony[1]["na_strone"] == 3)
    pusta = poza["dane"] == [] and poza["razem"] == 10 and poza["stron"] == 4 and poza["strona"] == 9
    return zgodne and pusta, ([len(s["dane"]) for s in strony], len(set(id_)))


@sprawdzenie(1, "Bledne parametry zapytania: 422 z komunikatami pol, takze dla nieznanego parametru")
def _():
    odp = zadanie("GET", "/api/v3/zamowienia?na_strone=100&sortuj=nazwa&strone=1")
    d = dokument(odp, 422)
    oczekiwane = {"na_strone": ["Zakres 1-50"], "sortuj": ["Dozwolone: data, region, przychod, id (z minusem: malejąco)"],
                  "strone": ["Parametr niedozwolony"]}
    e = dokument(zadanie("GET", "/api/v3/zamowienia?rok=2031&region=pl&strona=abc"), 422)
    oczekiwane_e = {"rok": ["Zakres 2020-2030"], "region": ["Dwie wielkie litery"], "strona": ["Wymagana liczba całkowita"]}
    zgodne = d.get("pola") == oczekiwane and d.get("blad") == "Niepoprawne dane" and d.get("kod") == 422 and e.get("pola") == oczekiwane_e
    return zgodne, d.get("pola")


@sprawdzenie(1, "Odczyt zamowienia: 200 i ten sam dokument co na liscie")
def _():
    element = lista(sortuj="id")["dane"][2]
    odp = zadanie("GET", f"/api/v3/zamowienia/{element['id']}")
    return dokument(odp, 200) == element, element["id"]


@sprawdzenie(1, "Brak zamowienia: 404 w formacie { blad, kod }, takze dla adresu spoza wzorca")
def _():
    a, b = zadanie("GET", "/api/v3/zamowienia/99999"), zadanie("GET", "/api/v3/zamowienia/abc")
    ok_a, szczegol = blad_jednolity(a, 404, "Nie znaleziono zamówienia")
    ok_b, _ = blad_jednolity(b, 404)
    return ok_a and ok_b, szczegol


# ------------------------------------------------------------------ zadanie 2

STAN["zapis"] = {}


@sprawdzenie(2, "POST poprawnego zamowienia: 201 i dokument z id")
def _():
    przed = liczba_zamowien()
    odp = wyslij(poprawny_dokument(data="2027-02-03"))
    d = dokument(odp, 201)
    STAN["zapis"] = {"odp": odp, "dok": d, "przed": przed}
    zgodne = set(d) == POLA and isinstance(d["id"], int) and d["data"] == "2027-02-03" and d["region"] == "PL"
    return zgodne, d


@sprawdzenie(2, "Kwoty w odpowiedzi sa liczbami JSON, nie napisami")
def _():
    d = STAN["zapis"].get("dok")
    if d is None:
        raise Brak("brak odpowiedzi 201 z poprzedniego sprawdzenia")
    zgodne = liczba(d["przychod"]) and liczba(d["koszt"]) and d["przychod"] == 1000.5 and d["koszt"] == 800
    return zgodne, (d["przychod"], d["koszt"])


@sprawdzenie(2, "Naglowek Location wskazuje nowe zamowienie, a odczyt pod nim je zwraca")
def _():
    odp, d = STAN["zapis"].get("odp"), STAN["zapis"].get("dok")
    if odp is None:
        raise Brak("brak odpowiedzi 201 z poprzedniego sprawdzenia")
    zgodne = lokalizacja(odp) == f"/api/v3/zamowienia/{d['id']}" and dokument(zadanie("GET", lokalizacja(odp)), 200) == d
    return zgodne, lokalizacja(odp)


@sprawdzenie(2, "Zamowienie trafilo do bazy (1000.50 i 800.00) i jest widoczne w filtrze rok=2027")
def _():
    d = STAN["zapis"].get("dok")
    if d is None:
        raise Brak("brak odpowiedzi 201 z poprzedniego sprawdzenia")
    wiersz = w_kontekscie(lambda: sql(f"SELECT data, region, przychod, koszt FROM zamowienie WHERE id = {int(d['id'])}").one())
    zgodne = str(wiersz[0]) == "2027-02-03" and wiersz[1] == "PL" and float(wiersz[2]) == 1000.5 and float(wiersz[3]) == 800
    filtr = lista(rok=2027)
    return zgodne and liczba_zamowien() == STAN["zapis"]["przed"] + 1 and filtr["razem"] == 1, tuple(wiersz)


@sprawdzenie(2, "Brak Content-Type: 415 z komunikatem")
def _():
    odp = zadanie("POST", "/api/v3/zamowienia", data='{"data": "2026-04-02"}')
    return blad_jednolity(odp, 415, "Wymagany nagłówek Content-Type: application/json")


@sprawdzenie(2, "Uciety dokument JSON: 400 Niepoprawny dokument JSON")
def _():
    odp = zadanie("POST", "/api/v3/zamowienia", data='{"data": "2026-04-02",', content_type="application/json")
    return blad_jednolity(odp, 400, "Niepoprawny dokument JSON")


@sprawdzenie(2, "Dokument niebedacy obiektem: 400 Oczekiwano obiektu JSON")
def _():
    odp = zadanie("POST", "/api/v3/zamowienia", data="[1, 2]", content_type="application/json")
    return blad_jednolity(odp, 400, "Oczekiwano obiektu JSON")


@sprawdzenie(2, "Pusty obiekt: 422 z czterema brakujacymi polami")
def _():
    d = dokument(wyslij({}), 422)
    return d.get("pola") == {p: ["Pole jest wymagane"] for p in ("data", "region", "przychod", "koszt")}, d.get("pola")


@sprawdzenie(2, "Bledne wartosci: 422 z komunikatem dla kazdego pola naraz")
def _():
    d = dokument(wyslij({"data": "2026-13-01", "region": "pl", "przychod": "abc", "koszt": -5}), 422)
    oczekiwane = {"data": ["Wymagana data w formacie RRRR-MM-DD"], "region": ["Dwie wielkie litery"],
                  "przychod": ["Wymagana liczba"], "koszt": ["Kwota nie może być ujemna"]}
    return d.get("pola") == oczekiwane and d.get("blad") == "Niepoprawne dane", d.get("pola")


@sprawdzenie(2, "Nieznany region XX: 422, pole region")
def _():
    d = dokument(wyslij(poprawny_dokument(region="XX")), 422)
    return d.get("pola") == {"region": ["Nieznany region"]}, d.get("pola")


@sprawdzenie(2, "Pola x i id w dokumencie: 422 Pole niedozwolone (klient nie nadaje id)")
def _():
    d = dokument(wyslij(poprawny_dokument(x=1, id=500)), 422)
    return d.get("pola") == {"x": ["Pole niedozwolone"], "id": ["Pole niedozwolone"]}, d.get("pola")


@sprawdzenie(2, "Odrzucone zadania nie zapisuja niczego w bazie")
def _():
    przed = liczba_zamowien()
    kody = [wyslij({}).status_code, wyslij(poprawny_dokument(region="XX")).status_code,
            wyslij(poprawny_dokument(koszt="abc")).status_code,
            zadanie("POST", "/api/v3/zamowienia", data="{}").status_code]
    return liczba_zamowien() == przed and set(kody) <= {400, 415, 422}, kody


@sprawdzenie(2, "Kazdy blad interfejsu ma ksztalt { blad, kod } (400, 404, 405, 415, 422)")
def _():
    odpowiedzi = [(400, zadanie("POST", "/api/v3/zamowienia", data="[", content_type="application/json")),
                  (404, zadanie("GET", "/api/v3/zamowienia/99999")),
                  (405, zadanie("DELETE", "/api/v3/zamowienia/1")),
                  (415, zadanie("POST", "/api/v3/zamowienia", data="{}")),
                  (422, wyslij({}))]
    wynik = [(kod, *blad_jednolity(odp, kod)) for kod, odp in odpowiedzi]
    return all(w[1] for w in wynik), [w[0] for w in wynik if not w[1]] or "komplet"


@sprawdzenie(2, "Polskie znaki wprost w JSON (bez sekwencji \\uXXXX)")
def _():
    tekst = tresc(zadanie("GET", "/api/v3/zamowienia/99999"))
    return "zamówienia" in tekst and "\\u00" not in tekst, tekst.strip()[:30]


@sprawdzenie(2, "Wyjatek CSRF tylko dla v3: formularz panelu nadal wymaga tokenu (400)")
def _():
    konta()
    odp = klient_goscia().post("/logowanie", data={"login": "anna", "haslo": HASLA["anna"]})
    return odp.status_code == 400, odp.status_code


# ------------------------------------------------------------------ zadanie 3

def sekret():
    return STAN["aplikacja"].config["SECRET_KEY"]


def adnotacja(odp, opis, kod=401):
    zgodne, szczegol = blad_jednolity(odp, kod, opis)
    return zgodne and (kod != 401 or odp.headers.get("WWW-Authenticate") == 'Bearer'), szczegol


@sprawdzenie(3, "POST /token: 200, token z trzech segmentow, typ Bearer, wygasa_za_s zgodne z konfiguracja (3600)")
def _():
    konta()
    odp = klient_goscia().post("/api/v3/token", json={"login": "anna", "haslo": HASLA["anna"]})
    d = dokument(odp, 200)
    zgodne = (set(d) == {"token", "typ", "wygasa_za_s"} and isinstance(d["token"], str) and d["token"].count(".") == 2
              and d["typ"] == "Bearer" and d["wygasa_za_s"] == 3600 == STAN["aplikacja"].config.get("API_TOKEN_WAZNOSC_S"))
    return zgodne, {k: v for k, v in d.items() if k != "token"}


@sprawdzenie(3, "Token: podpis URLSafeTimedSerializer (salt api-token), tresc to tylko id")
def _():
    from itsdangerous import URLSafeTimedSerializer

    t = token_api("anna")
    if t is None:
        raise Brak("punkt /api/v3/token nie wydaje tokenu")
    tresc_tokenu = URLSafeTimedSerializer(sekret(), salt="api-token").loads(t, max_age=60)
    return tresc_tokenu == {"id": konta()["anna"]}, tresc_tokenu


@sprawdzenie(3, "Zle haslo, nieistniejace konto i konto nieaktywne: 401, ta sama tresc i WWW-Authenticate")
def _():
    konta()
    k = klient_goscia()
    odpowiedzi = [k.post("/api/v3/token", json={"login": "anna", "haslo": "zle-haslo"}),
                  k.post("/api/v3/token", json={"login": "nikt", "haslo": "zle-haslo"}),
                  k.post("/api/v3/token", json={"login": "nieaktywny", "haslo": HASLA["nieaktywny"]})]
    wyniki = [adnotacja(o, KOMUNIKAT_LOGOWANIA) for o in odpowiedzi]
    return all(w[0] for w in wyniki) and len({o.get_data() for o in odpowiedzi}) == 1, [o.status_code for o in odpowiedzi]


@sprawdzenie(3, "POST /token: brak pola haslo to 422, brak Content-Type to 415")
def _():
    k = klient_goscia()
    a = dokument(k.post("/api/v3/token", json={"login": "anna"}), 422)
    b = k.post("/api/v3/token", data='{"login": "anna"}')
    return a.get("pola") == {"haslo": ["Pole jest wymagane"]} and b.status_code == 415, a.get("pola")


@sprawdzenie(3, "Brak naglowka Authorization lub schemat inny niz Bearer: 401 (lista, odczyt, zapis)")
def _():
    k = klient_goscia()
    wyniki = [adnotacja(k.get("/api/v3/zamowienia"), BRAK_TOKENU),
              adnotacja(k.get("/api/v3/zamowienia/1"), BRAK_TOKENU),
              adnotacja(k.post("/api/v3/zamowienia", json=poprawny_dokument()), BRAK_TOKENU),
              adnotacja(k.get("/api/v3/zamowienia", headers={"Authorization": "Basic YW5uYTpoYXNsbw=="}), BRAK_TOKENU)]
    return all(w[0] for w in wyniki), [w[1] for w in wyniki if not w[0]] or "komplet"


@sprawdzenie(3, "Token z blednym podpisem: 401 Nieprawidlowy token")
def _():
    t = token_api("anna")
    if t is None:
        raise Brak("punkt /api/v3/token nie wydaje tokenu")
    odp = klient_goscia().get("/api/v3/zamowienia", headers={"Authorization": "Bearer " + t[:-3] + "xyz"})
    return adnotacja(odp, "Nieprawidłowy token")


@sprawdzenie(3, "Token wygasly (waznosc 1 s): 401 Token wygasl")
def _():
    t = token_api("anna")
    if t is None:
        raise Brak("punkt /api/v3/token nie wydaje tokenu")
    konfiguracja = STAN["aplikacja"].config
    stara = konfiguracja["API_TOKEN_WAZNOSC_S"]
    konfiguracja["API_TOKEN_WAZNOSC_S"] = 1
    try:
        time.sleep(2.2)
        odp = klient_goscia().get("/api/v3/zamowienia", headers={"Authorization": "Bearer " + t})
    finally:
        konfiguracja["API_TOKEN_WAZNOSC_S"] = stara
    return adnotacja(odp, "Token wygasł")


@sprawdzenie(3, "Odczyt dla kazdej roli z tokenem: czytelnik, analityk, kierownik (200)")
def _():
    wyniki = {}
    for login in ("ewa", "anna", "marek"):
        t = token_api(login)
        if t is None:
            raise Brak("punkt /api/v3/token nie wydaje tokenu")
        naglowki = {"Authorization": "Bearer " + t}
        wyniki[login] = (zadanie("GET", "/api/v3/zamowienia", naglowki=naglowki).status_code,
                         zadanie("GET", "/api/v3/zamowienia/1", naglowki=naglowki).status_code)
    return all(w == (200, 200) for w in wyniki.values()), wyniki


@sprawdzenie(3, "Zapis: czytelnik 403 (komunikat jak w specyfikacji), analityk 201, kierownik 201")
def _():
    przed = liczba_zamowien()
    wynik, odpowiedzi = {}, {}
    for login in ("ewa", "anna", "marek"):
        t = token_api(login)
        if t is None:
            raise Brak("punkt /api/v3/token nie wydaje tokenu")
        odpowiedzi[login] = wyslij(poprawny_dokument(data="2027-05-05"), naglowki={"Authorization": "Bearer " + t})
        wynik[login] = odpowiedzi[login].status_code
    zgodne = wynik == {"ewa": 403, "anna": 201, "marek": 201} and liczba_zamowien() == przed + 2
    return zgodne and blad_jednolity(odpowiedzi["ewa"], 403, "Brak uprawnień do tej operacji")[0], wynik


@sprawdzenie(3, "Kolejnosc kontroli: token (401), rola (403), dopiero potem dokument (415, 422)")
def _():
    k = klient_goscia()
    bez_tokenu = k.post("/api/v3/zamowienia", data="to nie jest JSON").status_code
    czytelnik = k.post("/api/v3/zamowienia", json={}, headers={"Authorization": "Bearer " + (token_api("ewa") or "")}).status_code
    analityk = k.post("/api/v3/zamowienia", json={}, headers={"Authorization": "Bearer " + (token_api("anna") or "")}).status_code
    return (bez_tokenu, czytelnik, analityk) == (401, 403, 422), (bez_tokenu, czytelnik, analityk)


@sprawdzenie(3, "Rola z bazy przy kazdym zadaniu: po zmianie roli ten sam token daje 403")
def _():
    konta()
    nowe_konto("zmienny", "analityk")
    t = token_api("zmienny")
    if t is None:
        raise Brak("punkt /api/v3/token nie wydaje tokenu")
    naglowki = {"Authorization": "Bearer " + t}
    przed = klient_goscia().post("/api/v3/zamowienia", json={}, headers=naglowki).status_code
    w_kontekscie(lambda: (sql("UPDATE uzytkownik SET rola = 'czytelnik' WHERE login = 'zmienny'"), baza().session.commit()))
    po = klient_goscia().post("/api/v3/zamowienia", json={}, headers=naglowki).status_code
    return (przed, po) == (422, 403), (przed, po)


@sprawdzenie(3, "Konto dezaktywowane po wydaniu tokenu: 401 Nieprawidlowy token")
def _():
    konta()
    nowe_konto("tymczasowy", "analityk")
    t = token_api("tymczasowy")
    if t is None:
        raise Brak("punkt /api/v3/token nie wydaje tokenu")
    naglowki = {"Authorization": "Bearer " + t}
    przed = klient_goscia().get("/api/v3/zamowienia", headers=naglowki).status_code
    w_kontekscie(lambda: (sql("UPDATE uzytkownik SET aktywne = 0 WHERE login = 'tymczasowy'"), baza().session.commit()))
    odp = klient_goscia().get("/api/v3/zamowienia", headers=naglowki)
    zgodne, szczegol = adnotacja(odp, "Nieprawidłowy token")
    return przed == 200 and zgodne, (przed, szczegol)


@sprawdzenie(3, "Sesja z ciasteczkiem nie zastepuje tokenu: zalogowany panel dostaje 401")
def _():
    k = klient_dla("anna")
    return adnotacja(k.get("/api/v3/zamowienia"), BRAK_TOKENU)


# --- dokumentacja

def specyfikacja():
    if "spec" not in STAN:
        odp = klient_goscia().get("/api/v3/openapi.json")
        STAN["spec"] = dokument(odp, 200)
    return STAN["spec"]


def rozwin(spec, obiekt):
    """Zastępuje odwołanie $ref obiektem z components."""
    while isinstance(obiekt, dict) and "$ref" in obiekt:
        wezel = spec
        for czesc in obiekt["$ref"].lstrip("#/").split("/"):
            wezel = wezel[czesc]
        obiekt = wezel
    return obiekt


def operacja(spec, metoda, koniec):
    """Operacja o danej metodzie dla ścieżki kończącej się wskazanym fragmentem."""
    for sciezka, opis in spec.get("paths", {}).items():
        if re.sub(r"\{[^}]+\}", "{}", sciezka) == "/api/v3" + koniec and metoda in opis:
            return opis[metoda]
    raise Brak(f"brak operacji {metoda.upper()} /api/v3{koniec} w dokumentacji")


def operacje_w_kodzie():
    wynik = set()
    for regula in STAN["aplikacja"].url_map.iter_rules():
        if regula.rule.startswith("/api/v3/") and regula.rule not in ("/api/v3/docs", "/api/v3/openapi.json"):
            sciezka = re.sub(r"<(?:\w+:)?\w+>", "{}", regula.rule)
            wynik |= {(m, sciezka) for m in regula.methods if m in {"GET", "POST", "PUT", "PATCH", "DELETE"}}
    return wynik


@sprawdzenie(3, "openapi.json: 200, wersja 3.0.x, dokument poprawny wg standardu")
def _():
    try:
        from openapi_spec_validator import validate
    except ImportError:
        raise Brak("brak pakietu openapi-spec-validator w srodowisku") from None
    spec = specyfikacja()
    validate(spec)
    return str(spec.get("openapi", "")).startswith("3.0") and bool(spec.get("info", {}).get("title")), spec.get("openapi")


@sprawdzenie(3, "Operacje w dokumentacji odpowiadaja trasom aplikacji (4 operacje)")
def _():
    spec = specyfikacja()
    w_dok = {(m.upper(), re.sub(r"\{[^}]+\}", "{}", s)) for s, o in spec["paths"].items() for m in o
             if m in {"get", "post", "put", "patch", "delete"}}
    kod = operacje_w_kodzie()
    oczekiwane = {("GET", "/api/v3/zamowienia"), ("POST", "/api/v3/zamowienia"),
                  ("GET", "/api/v3/zamowienia/{}"), ("POST", "/api/v3/token")}
    return w_dok == kod == oczekiwane, f"kod {len(kod)}, dok. {len(w_dok)}"


@sprawdzenie(3, "Uwierzytelnianie: schemat bearerAuth; token bez blokady, pozostale operacje z bearerAuth")
def _():
    spec = specyfikacja()
    schemat = spec.get("components", {}).get("securitySchemes", {}).get("bearerAuth", {})
    chronione = [operacja(spec, "get", "/zamowienia"), operacja(spec, "get", "/zamowienia/{}"), operacja(spec, "post", "/zamowienia")]
    zabezpieczone = all({"bearerAuth": []} in o.get("security", []) for o in chronione)
    wydanie = operacja(spec, "post", "/token").get("security") == []
    return schemat.get("type") == "http" and schemat.get("scheme") == "bearer" and zabezpieczone and wydanie, (schemat.get("scheme"), wydanie)


@sprawdzenie(3, "Model zamowienia: wymagane pola, wzorzec regionu, id tylko do odczytu")
def _():
    spec = specyfikacja()
    tresc_zadania = operacja(spec, "post", "/zamowienia")["requestBody"]["content"]["application/json"]["schema"]
    model = rozwin(spec, tresc_zadania)
    wl = model.get("properties", {})
    zgodne = (set(model.get("required", [])) == {"data", "region", "przychod", "koszt"}
              and wl.get("region", {}).get("pattern") == "^[A-Z]{2}$" and wl.get("id", {}).get("readOnly") is True
              and wl.get("data", {}).get("format") == "date" and wl.get("przychod", {}).get("type") == "number")
    return zgodne, sorted(wl)


@sprawdzenie(3, "Parametry listy ze schematu: strona, na_strone, rok, region, sortuj (lista wartosci)")
def _():
    spec = specyfikacja()
    parametry = [rozwin(spec, p) for p in operacja(spec, "get", "/zamowienia").get("parametry", operacja(spec, "get", "/zamowienia").get("parameters", []))]
    wg_nazwy = {p["name"]: p for p in parametry if p.get("in") == "query"}
    sortuj = wg_nazwy.get("sortuj", {}).get("schema", {})
    zgodne = set(wg_nazwy) == {"strona", "na_strone", "rok", "region", "sortuj"} and "-data" in sortuj.get("enum", [])
    return zgodne and wg_nazwy["na_strone"]["schema"].get("maximum") == 50, sorted(wg_nazwy)


@sprawdzenie(3, "Odpowiedzi opisane: kody 200, 401, 403, 404, 415, 422 i naglowek Location")
def _():
    spec = specyfikacja()
    lista_ = set(operacja(spec, "get", "/zamowienia")["responses"])
    jedno = set(operacja(spec, "get", "/zamowienia/{}")["responses"])
    zapis = operacja(spec, "post", "/zamowienia")["responses"]
    naglowek = "Location" in rozwin(spec, zapis.get("201", {})).get("headers", {})
    zgodne = {"200", "401", "422"} <= lista_ and {"200", "401", "404"} <= jedno and {"201", "401", "403", "415", "422"} <= set(zapis)
    return zgodne and naglowek, (sorted(lista_), sorted(jedno), sorted(zapis))


@sprawdzenie(3, "Strona /api/v3/docs: Swagger UI czyta /api/v3/openapi.json (bez tokenu)")
def _():
    odp = klient_goscia().get("/api/v3/docs")
    html = tresc(odp)
    zgodne = odp.status_code == 200 and "swagger-ui-bundle" in html and "/api/v3/openapi.json" in html
    return zgodne, odp.status_code


@sprawdzenie(3, "Panel i starsze wersje bez zmian: strona startowa, /api/kpi i /api/v2/kpi (sesja), gosc 401")
def _():
    k = klient_goscia()
    start, v2_gosc = k.get("/"), k.get("/api/v2/kpi")
    zalogowany = klient_dla("anna")
    a, b = zalogowany.get("/api/kpi"), zalogowany.get("/api/v2/kpi")
    zgodne = start.status_code == 200 and v2_gosc.status_code == 401 and a.status_code == b.status_code == 200
    return zgodne, (start.status_code, v2_gosc.status_code, a.status_code, b.status_code)

# --------------------------------------------------------------------- raport

def main():
    STAN["aplikacja"], STAN["uklad"] = zaladuj_aplikacje()
    zastosuj_migracje()

    print("Weryfikacja cwiczen 8")
    print(f"Katalog: {KORZEN}")
    print(f"Uklad aplikacji: {STAN['uklad']}")
    print(f"Baza tymczasowa: migracje {'zastosowane' if STAN['migracje'] == 'ok' else 'niezastosowane (' + str(STAN['migracje']) + ')'}")
    razem = {}
    biezace = None
    for numer, opis, funkcja in SPRAWDZENIA:
        if numer != biezace:
            print("-" * 74)
            biezace = numer
        try:
            zgodne, szczegol = funkcja()
        except Exception as blad:  # noqa: BLE001 — każdy wyjątek to wynik niezgodny
            zgodne = False
            szczegol = str(blad) if isinstance(blad, Brak) else f"{type(blad).__name__}: {blad}"
        zgodne = bool(zgodne)
        szczegol = str(szczegol).replace("\n", " ")[:40]
        print(f"[{'OK  ' if zgodne else 'BLAD'}] Z{numer} {opis:78.78s} {szczegol}")
        razem.setdefault(numer, []).append(zgodne)
    print("-" * 74)
    for numer in sorted(razem):
        print(f"Zadanie {numer}: {sum(razem[numer])}/{len(razem[numer])}")
    zgodne = sum(sum(w) for w in razem.values())
    wszystkie = sum(len(w) for w in razem.values())
    print(f"Sprawdzenia zakonczone powodzeniem: {zgodne}/{wszystkie}")
    shutil.rmtree(KATALOG_TYMCZASOWY, ignore_errors=True)
    return 0 if zgodne == wszystkie else 1


if __name__ == "__main__":
    sys.exit(main())
