import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation
from sqlalchemy import func
from app.extensions import db
from app.models import Zamowienie
from sqlalchemy.exc import IntegrityError
from app.models import Raport, Zamowienie
from sqlalchemy import func
from .extensions import db
from .models import Zamowienie

def dostepne_regiony():
    zapytanie = db.select(Zamowienie.region).distinct().order_by(Zamowienie.region)
    return list(db.session.scalars(zapytanie).all())


def zawez(zapytanie, region, rok):
    if region:
        zapytanie = zapytanie.where(Zamowienie.region == region)
    if rok:
        zapytanie = zapytanie.where(
            Zamowienie.data >= date(rok, 1, 1),
            Zamowienie.data < date(rok + 1, 1, 1),
        )
    return zapytanie


def policz_wskazniki(region=None, rok=None):
    zapytanie = zawez(
        db.select(
            func.count().label("liczba_zamowien"),
            func.coalesce(func.sum(Zamowienie.przychod), 0).label("przychod"),
            func.coalesce(func.sum(Zamowienie.koszt), 0).label("koszt"),
        ),
        region,
        rok,
    )
    wiersz = db.session.execute(zapytanie).one()
    przychod = Decimal(wiersz.przychod)
    koszt = Decimal(wiersz.koszt)
    marza = round((przychod - koszt) / przychod, 4) if przychod else Decimal("0")

    return {
        "region": region if region else "wszystkie",
        "liczba_zamowien": wiersz.liczba_zamowien,
        "przychod": przychod,
        "koszt": koszt,
        "marza": marza,
    }


def zestawienie_regionow():
    zapytanie = (
        db.select(
            Zamowienie.region,
            func.count().label("liczba_zamowien"),
            func.coalesce(func.sum(Zamowienie.przychod), 0).label("przychod"),
            func.coalesce(func.sum(Zamowienie.koszt), 0).label("koszt"),
        )
        .group_by(Zamowienie.region)
        .order_by(Zamowienie.region)
    )
    wyniki = []
    for wiersz in db.session.execute(zapytanie):
        przychod = Decimal(wiersz.przychod)
        koszt = Decimal(wiersz.koszt)
        marza = round((przychod - koszt) / przychod, 4) if przychod else Decimal("0")
        wyniki.append(
            {
                "region": wiersz.region,
                "liczba_zamowien": wiersz.liczba_zamowien,
                "przychod": przychod,
                "koszt": koszt,
                "marza": marza,
            }
        )
    return wyniki

lista_RAPORTY = []


def zapisz_raport(rok, region, uwagi="", szczegoly=False, autor_id=None):
    raport = Raport(rok=rok, region=region, uwagi=uwagi, szczegoly=szczegoly, autor_id=autor_id)
    db.session.add(raport)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None
    return raport


def wykaz_raportow():
    zapytanie = db.select(Raport).order_by(Raport.rok.desc(), Raport.region)
    return list(db.session.scalars(zapytanie).all())


def raporty_roku(rok):
    zapytanie = (
        db.select(Raport)
        .where(Raport.rok == rok)
        .order_by(Raport.region)
    )
    return [
        {"rok": r.rok, "region": r.region, "uwagi": r.uwagi}
        for r in db.session.scalars(zapytanie).all()
    ]



WYMAGANE_KOLUMNY = {"data", "region", "przychod", "koszt"}


def wczytaj_zbior(strumien):
    tekst = strumien.read().decode("utf-8")
    odczyt = csv.DictReader(io.StringIO(tekst))

    brak = WYMAGANE_KOLUMNY - set(odczyt.fieldnames or [])
    if brak:
        raise ValueError("brak kolumn: " + ", ".join(sorted(brak)))

    numer = 1
    try:
        for numer, w in enumerate(odczyt, start=2):
            zamowienie = Zamowienie(
                data=date.fromisoformat(w["data"].strip()),
                region=w["region"].strip(),
                przychod=Decimal(w["przychod"].strip()),
                koszt=Decimal(w["koszt"].strip()),
            )
            db.session.add(zamowienie)
        db.session.commit()
    except (ValueError, InvalidOperation) as blad:
        db.session.rollback()
        raise ValueError(f"wiersz {numer}: niepoprawna data lub liczba") from blad

    return numer - 1

def raport_dostepny(id_raportu, uzytkownik):
    zapytanie = db.select(Raport).where(Raport.id == id_raportu)
    if not uzytkownik.ma_role("kierownik"):
        zapytanie = zapytanie.where(Raport.autor_id == uzytkownik.id)
    return db.session.scalar(zapytanie)

def szukaj_zamowien(region=None, rok=None, sortuj="-data", strona=1, na_strone=10):
    kolumny = {
        "id": Zamowienie.id,
        "data": Zamowienie.data,
        "region": Zamowienie.region,
        "przychod": Zamowienie.przychod,
    }
    nazwa_pola = sortuj.lstrip("-")
    kolumna = kolumny[nazwa_pola]
    kolejnosc = kolumna.desc() if sortuj.startswith("-") else kolumna.asc()

    liczenie = db.select(func.count()).select_from(Zamowienie)
    razem = db.session.scalar(zawez(liczenie, region=region, rok=rok))

    zapytanie = (
        zawez(db.select(Zamowienie), region=region, rok=rok)
        .order_by(kolejnosc, Zamowienie.id.asc())
        .limit(na_strone)
        .offset((strona - 1) * na_strone)
    )
    zamowienia = db.session.scalars(zapytanie).all()
    return zamowienia, razem

def znajdz_zamowienie(id_zamowienia):
    return db.session.get(Zamowienie, id_zamowienia)

def dodaj_zamowienie(data, region, przychod, koszt):
    zamowienie = Zamowienie(
        data=data,
        region=region,
        przychod=przychod,
        koszt=koszt,
    )
    db.session.add(zamowienie)
    db.session.commit()
    return zamowienie