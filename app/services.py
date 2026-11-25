import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation
from sqlalchemy import func
from app.extensions import db
from app.models import Zamowienie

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


def zapisz_raport(rok: int, region: str, uwagi: str = ""):
    lista_RAPORTY.append({"rok": rok, "region": region, "uwagi": uwagi})


def wykaz_raportow() -> list:
    return lista_RAPORTY


def raporty_roku(rok: int) -> list:
    return [r for r in lista_RAPORTY if r["rok"] == rok]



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