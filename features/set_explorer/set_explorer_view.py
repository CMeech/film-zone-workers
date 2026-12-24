from flask import Blueprint, render_template

from libs.auth.require_auth import require_auth


set_explorer_bp = Blueprint("set_explorer", __name__)


@set_explorer_bp.route("/", methods=["GET"])
@require_auth
def index():
    return render_template("set-explorer/set-explorer.html")
