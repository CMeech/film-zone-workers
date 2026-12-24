
from flask import Blueprint, abort, render_template, request
from werkzeug.exceptions import HTTPException

from features.resources import resource_repository
from features.resources import worker_storage
from features.users.role import Role
from libs.auth.pre_authorize import pre_authorize
from libs.auth.require_auth import require_auth
from libs.auth.team_required import team_required
from libs.context.user_context import get_active_team_id
from libs.logging.logging import logger

resource_bp = Blueprint('resource', __name__)

ALLOWED_EXTENSIONS = {'pdf', 'pptx'}
FIRST_PRINTABLE_ASCII = ord(" ")
ASCII_DELETE = 0x7F

def get_mime_type(filename: str) -> str:
    extension = filename.rsplit('.', 1)[1].lower()
    mime_types = {
        'pdf': 'application/pdf',
        'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
    }
    return mime_types.get(extension, 'application/octet-stream')


def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@resource_bp.route('/list', methods=['GET'])
@require_auth
@team_required
def list_resources():
    return render_template("resources/list-resources.html")


@resource_bp.route('/list/partial', methods=['GET'])
@require_auth
@team_required
def list_resources_partial():
    try:
        team_id = get_active_team_id()
        resources = resource_repository.get_resources_by_team_id(team_id)
        return render_template("resources/list-resources-partial.html", resources=resources)
    except Exception as e:
        logger.error(f"Failed to list resources: {e}")
        return {"error": "Failed to retrieve resources"}, 500

@resource_bp.route('/create', methods=['POST'])
@require_auth
@pre_authorize([Role.ADMIN, Role.COACH])
@team_required
def create_resource():
    logger.debug(f"Request Content-Length: {request.content_length}")

    if 'file' not in request.files:
        return {"error": "No file part"}, 400

    file = request.files['file']
    if file.filename == '':
        return {"error": "No selected file"}, 400

    if not file or not allowed_file(file.filename):
        return {"error": "Invalid file type. Only PDF and PPTX files are allowed."}, 400

    display_name = file.filename.replace("\\", "/").rsplit("/", 1)[-1]
    # The display name is reused in the Content-Disposition header.
    has_ascii_control_character = any(
        ord(character) < FIRST_PRINTABLE_ASCII or ord(character) == ASCII_DELETE
        for character in display_name
    )
    if has_ascii_control_character:
        return {"error": "Invalid filename"}, 400

    try:
        worker_storage.upload(file.stream, display_name, get_active_team_id())
    except Exception as e:
        logger.error(f"Failed to create resource: {e}")
        return {"error": "Failed to upload resource"}, 500
    return {"message": "Resource uploaded successfully"}, 200

@resource_bp.route('/view/<int:resource_id>', methods=['GET'])
@require_auth
@team_required
def view_resource(resource_id: int):
    try:
        resource = resource_repository.get_resource_by_id(resource_id)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to retrieve resource: {e}")
        abort(500)

    if not resource:
        abort(404)

    # Check if user has access to this team's resources
    team_id = get_active_team_id()
    if resource.team_id != team_id:
        abort(403)

    try:
        return worker_storage.view(resource, get_mime_type(resource.filename))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to retrieve resource: {e}")
        abort(500)

@resource_bp.route('/delete/<int:resource_id>', methods=['DELETE'])
@require_auth
@pre_authorize([Role.ADMIN, Role.COACH])
@team_required
def delete_resource(resource_id: int):
    try:
        resource = resource_repository.get_resource_by_id(resource_id)
        if not resource:
            return {"error": "Resource not found"}, 404

        # Check if user has access to this team's resources
        team_id = get_active_team_id()
        if resource.team_id != team_id:
            return {"error": "Unauthorized"}, 403

        worker_storage.delete(resource)
        return {"message": "Resource deleted successfully"}, 200
    except Exception as e:
        logger.error(f"Failed to delete resource: {e}")
        return {"error": "Failed to delete resource"}, 500

@resource_bp.route('/whiteboard', methods=['GET'])
@require_auth
def interactive_whiteboard():
    return render_template("resources/interactive/whiteboard.html")
