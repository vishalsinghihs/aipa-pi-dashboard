from pathlib import Path
from flask import Blueprint, send_from_directory

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")
dashboard_dir = Path(__file__).resolve().parent / "dashboard"

@dashboard_bp.route("/", defaults={"filename": "index.html"})
@dashboard_bp.route("/<path:filename>")
def dashboard_file(filename):
    return send_from_directory(dashboard_dir, filename)
