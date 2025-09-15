# ---------------------------------------------------------------------
# Request Validation Helpers (Simplified)
# ---------------------------------------------------------------------
from datetime import datetime
from typing import Dict, Any
from flask import request, jsonify
from common.config.logging_config import setup_logger
logger = setup_logger("glossary_api")

def extract_request_data() -> Dict[str, Any]:
    """Extract and validate request data from JSON body or query parameters."""
    try:
        if request.method in ["POST", "PUT", "PATCH"]:
            return request.get_json() or {}
        else:
            return dict(request.args)
    except Exception as e:
        logger.warning(f"Failed to parse request data: {e}")
        raise ValueError("Invalid request data format")


def create_error_response(error_type: str, message: str, status_code: int = 400, details: Dict = None) -> tuple:
    """Create standardized error response."""
    response = {
        "status": "error",
        "error_type": error_type,
        "message": message,
        "timestamp": datetime.utcnow().isoformat() + "Z"
    }
    if details:
        response["details"] = details

    return jsonify(response), status_code


def create_success_response(data: Any, message: str = "Operation successful") -> Dict[str, Any]:
    """Create standardized success response."""
    return jsonify({
        "status": "success",
        "message": message,
        "data": data,
        "timestamp": datetime.utcnow().isoformat() + "Z"
    })
