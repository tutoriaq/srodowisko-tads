from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
    flash,
)
from app.services import (
    dostepne_regiony,
    policz_wskazniki,
    raport_dostepny,
    raporty_roku,
    zapisz_raport,
    zestawienie_regionow,
    wykaz_raportow,
    wczytaj_zbior,  # <--- TUTAJ DODANO IMPORT
)
from app.forms import FiltrForm, RaportForm, ZbiorForm
from datetime import date
from werkzeug.utils import secure_filename
from flask_wtf.file import FileAllowed, FileField, FileRequired
from flask_login import login_required
from app.decorators import rola_wymagana
from flask_login import current_user, login_required

panel_bp = Blueprint("panel", __name__)

ROK_DOMYSLNY = 2026


@panel_bp.get("/")
def index():
    return render_template("index.html")


@panel_bp.get("/kpi")
@login_required
def kpi():
    formularz = FiltrForm(request.args)
    regiony = dostepne_regiony()
    
    # Konfiguracja listy wyboru regionów (pusta opcja + dostępne regiony)
    formularz.region.choices = [("", "wszystkie")] + [(r, r) for r in regiony]

    region = rok = None
    if formularz.validate():
        region = formularz.region.data or None
        rok = formularz.rok.data or None
    else:
        flash("Kryteria zawężenia zostały pominięte", "warning")

    stats = policz_wskazniki(region, rok)
    zestawienie = zestawienie_regionow()

    return render_template(
        "panel.html",
        formularz=formularz,
        wskazniki=stats,
        zestawienie=zestawienie,
        dzisiaj=date.today()
    )


@panel_bp.get("/regiony/<kod>")
@login_required
def region(kod):
    regiony = dostepne_regiony()

    if kod not in regiony:
        abort(404, description=f"Nieznany region: {kod}")

    stats = policz_wskazniki(kod)
    zestawienie = zestawienie_regionow()

    return render_template(
        "panel.html",
        wskazniki=stats,
        zestawienie=zestawienie,
        dzisiaj=date.today()
    )


@panel_bp.get("/raporty/", defaults={"rok": ROK_DOMYSLNY})
@panel_bp.get("/raporty/<int(min=2020, max=2030):rok>")
@login_required
def raport(rok):
    raporty = raporty_roku(rok)
    return render_template("report.html", rok=rok, zapisane=raporty)

@panel_bp.route("/raporty/nowy", methods=["GET", "POST"])
@rola_wymagana("analityk", "kierownik")
def nowy_raport():
    istniejace = {(r.rok, r.region) for r in wykaz_raportow()}
    formularz = RaportForm(istniejace=istniejace)
    formularz.region.choices = [(k, k) for k in dostepne_regiony()]

    if formularz.validate_on_submit():
        if zapisz_raport(
            formularz.rok.data,
            formularz.region.data,
            formularz.uwagi.data or "",
            formularz.szczegoly.data,
            autor_id=current_user.id,
        ):
            flash(f"Raport za rok {formularz.rok.data} zapisany", "success")
            return redirect(url_for("panel.raport", rok=formularz.rok.data), 303)
        formularz.rok.errors.append("Raport za ten rok i region już istnieje")

    status = 422 if formularz.errors else 200
    return render_template("new_report.html", formularz=formularz), status


@panel_bp.get("/stary-panel")
@login_required
def stary_panel():
    return redirect(url_for("panel.kpi"), code=301)


@panel_bp.route("/wczytaj", methods=["GET", "POST"])
@rola_wymagana("kierownik")
def wczytaj():
    formularz = ZbiorForm()
    if formularz.validate_on_submit():
        plik = formularz.plik.data
        nazwa = secure_filename(plik.filename)
        try:
            liczba = wczytaj_zbior(plik.stream)
            flash(f"Wczytano {liczba} zamówień z pliku {nazwa}", "success")
            return redirect(url_for("panel.wczytaj"), 303)
        except ValueError as blad:
            formularz.plik.errors.append(f"Niepoprawna zawartość: {blad}")

    status = 422 if formularz.errors else 200
    return render_template("upload.html", formularz=formularz), status

@panel_bp.get("/raporty/<int:id_raportu>/szczegoly")
@login_required
def szczegoly_raportu(id_raportu):
    raport = raport_dostepny(id_raportu, current_user)
    if raport is None:
        abort(404)
    return render_template("report_details.html", raport=raport)