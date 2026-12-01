from __future__ import annotations

from flask import Blueprint, render_template
from flask.typing import ResponseReturnValue

from app.deps import services
from app.routes_helpers import invalid_month_response, request_month
from app.shared.http import login_required

bp = Blueprint("dashboard", __name__)


@bp.get("/")
@login_required
def index() -> ResponseReturnValue:
    month = request_month()
    if month is None:
        return invalid_month_response()
    summary = services().dashboard.summary(month)
    return render_template("dashboard/index.html", month=month, summary=summary)
