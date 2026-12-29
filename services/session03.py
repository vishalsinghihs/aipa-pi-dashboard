from flask import Blueprint, render_template


spreadsheet_bp = Blueprint("spreadsheet", __name__)


@spreadsheet_bp.route("/session/3")
def session03():
    return render_template("session03.html")
