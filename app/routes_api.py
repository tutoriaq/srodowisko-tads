from decimal import Decimal
from flask import Blueprint, abort, jsonify, request
from app.decorators import wymagany_parametr
from app.services import (
    dostepne_regiony,
    policz_wskazniki,
    raporty_roku,
)
from app.validators import parametr_int
from flask_login import login_required

api_bp = Blueprint("api", __name__)


def jako_liczby(slownik):
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in slownik.items()}


@api_bp.get("/kpi")
@login_required
def kpi():
    region = request.args.get("region")
    rok = request.args.get("rok", type=int)
    regiony = dostepne_regiony()

    if region and region not in regiony:
        abort(404, description=f"Nieznany region: {region}")

    stats = policz_wskazniki(region, rok)
    return jsonify(jako_liczby(stats))


@api_bp.get("/raporty")
@login_required
@wymagany_parametr("rok")
def raporty():
    rok = parametr_int("rok", 2020, 2030)
    dane = raporty_roku(rok)
    return jsonify(rok=rok, raporty=dane)