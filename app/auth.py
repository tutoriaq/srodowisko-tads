import logging
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db, login_manager
from app.forms import LogowanieForm
from app.models import Uzytkownik
from flask import jsonify, request

logger = logging.getLogger(__name__)
auth_bp = Blueprint("auth", __name__)

# Skrót atrapy generowany raz przy starcie modułu
SKROT_ATRAPY = generate_password_hash("atrapa")


@login_manager.user_loader
def wczytaj_uzytkownika(id_uzytkownika):
    return db.session.get(Uzytkownik, int(id_uzytkownika))


def adres_powrotu():
    cel = request.args.get("next", "")
    # Akceptujemy tylko względne ścieżki: zaczynające się od '/', ale nie od '//' i bez '\'
    if cel.startswith("/") and not cel.startswith("//") and "\\" not in cel:
        return cel
    return url_for("panel.index")


def zweryfikuj(uzytkownik, haslo):
    if uzytkownik is None:
        check_password_hash(SKROT_ATRAPY, haslo)
        return False
    return uzytkownik.sprawdz_haslo(haslo)


@auth_bp.route("/logowanie", methods=["GET", "POST"])
def logowanie():
    formularz = LogowanieForm()
    if formularz.validate_on_submit():
        uzytkownik = db.session.scalar(
            db.select(Uzytkownik).where(Uzytkownik.login == formularz.login.data)
        )
        if zweryfikuj(uzytkownik, formularz.haslo.data) and uzytkownik.is_active:
            login_user(uzytkownik, remember=formularz.zapamietaj.data)
            flash(f"Zalogowano jako {uzytkownik.login}", "success")
            return redirect(adres_powrotu(), 303)

        logger.warning("Nieudana próba logowania dla loginu: %s", formularz.login.data)
        flash("Nieprawidłowy login albo hasło", "danger")
        return render_template("auth/login.html", formularz=formularz), 401

    status = 422 if formularz.errors else 200
    return render_template("auth/login.html", formularz=formularz), status


@auth_bp.post("/wylogowanie")
@login_required
def wylogowanie():
    logout_user()
    flash("Wylogowano", "info")
    return redirect(url_for("panel.index"), 303)

@login_manager.unauthorized_handler
def brak_uwierzytelnienia():
    if request.path.startswith("/api"):
        return jsonify(blad="Wymagane uwierzytelnienie", kod=401), 401
    flash(login_manager.login_message, login_manager.login_message_category)
    return redirect(url_for("auth.logowanie", next=request.full_path if request.query_string else request.path), 302)