import click
from app.services import wczytaj_zbior
import click
from app.extensions import db
from app.models import Uzytkownik

MIN_DLUGOSC_HASLA = 12

def zarejestruj_polecenia(app):
    @app.cli.command("create-user")
    @click.argument("login")
    @click.option(
        "--role",
        type=click.Choice(["czytelnik", "analityk", "kierownik"]),
        default="analityk",
        show_default=True,
        help="Rola przypisana do konta."
    )
    @click.password_option()
    def create_user(login, role, password):
        if len(password) < MIN_DLUGOSC_HASLA:
            raise click.ClickException(
                f"Hasło musi mieć co najmniej {MIN_DLUGOSC_HASLA} znaków"
            )

        istniejacy = db.session.scalar(
            db.select(Uzytkownik).where(Uzytkownik.login == login)
        )
        if istniejacy is not None:
            raise click.ClickException(f"Konto {login} już istnieje")

        konto = Uzytkownik(login=login, rola=role)
        konto.ustaw_haslo(password)
        db.session.add(konto)
        db.session.commit()
        click.echo(f"Utworzono konto {login} ({role})")