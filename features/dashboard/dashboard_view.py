from flask import Blueprint, render_template

from libs.auth.require_auth import require_auth

dashboard_bp = Blueprint('dashboard', __name__)

@dashboard_bp.route('/', methods=['GET'])
@require_auth
def index():
    return render_template('dashboard/dashboard.html')