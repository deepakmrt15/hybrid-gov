# glossary_api.py - Flask API Layer for DiagnosticDATAGovernance
"""
Clean Flask API layer following separation of concerns.
Handles HTTP requests/responses only - delegates business logic to orchestrator.
Uses existing reusable components for auth, audit, and config.
Enhanced with comprehensive security decorator using security_app.py
FULLY WIRED - ORCHESTRATOR ACTIVE
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
from typing import Dict, Any, Optional
import traceback
from datetime import datetime
from functools import wraps

from glossaryservice.service.helpers.api_req_res_helper import (
    extract_request_data, create_error_response, create_success_response)
# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.common_config import load_and_validate_config
from common.config.logging_config import setup_logger
from securityservice.security_app import authorize_request, SecurityDecision, ReasonCode

# Import orchestrator - FULLY WIRED ✅
from glossaryservice.service.glossary_orchestrator import GlossaryOrchestrator

# Initialize Flask app
app = Flask(__name__)
CORS(app)

# Load configuration and setup logging
try:
    config = load_and_validate_config()
    logger = setup_logger("glossary_api")
    audit_logger = AuditLogger("glossary-api", log_file="glossary_api_audit.log")

    # Initialize orchestrator - FULLY WIRED ✅
    orchestrator = GlossaryOrchestrator(config, logger, audit_logger)

    logger.info("✅ Glossary API FULLY WIRED and initialized successfully")
    audit_logger.info("API_INIT", "Glossary API service started with orchestrator active", {
        "version": "1.0.0",
        "orchestrator_active": True
    })

except Exception as e:
    print(f"❌ Failed to initialize Glossary API: {e}")
    raise


# ---------------------------------------------------------------------
# Security Decorator using comprehensive security modules
# ---------------------------------------------------------------------
def require_permission(action: str, resource_template: str = None, service: str = "glossary"):
    """
    Security decorator that validates authentication and authorization.
    Uses the comprehensive security_app.authorize_request() for multi-layered validation.

    Args:
        action: Permission action (e.g., 'sync', 'delete', 'read', 'search')
        resource_template: Resource path template (can use {project_id}, {glossary_id} placeholders)
        service: Service name for permission resolution ('glossary', 'metadata', etc.)
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            try:
                # Build resource path by substituting placeholders with actual values
                resource = resource_template
                if resource_template and "{project_id}" in resource_template:
                    resource = resource_template.format(
                        project_id=config.get("PROJECT_ID"),
                        location=config.get("LOCATION"),
                        glossary_id=config.get("GLOSSARY_ID")
                    )

                # Log authorization attempt
                audit_logger.info(
                    "AUTHORIZATION_REQUEST",
                    f"Authorization requested for {action} on {service}",
                    {
                        "action": action,
                        "resource": resource,
                        "service": service,
                        "endpoint": request.path,
                        "method": request.method
                    }
                )

                # Use comprehensive security validation
                security_decision = authorize_request(
                    action=action,
                    resource=resource,
                    service=service,
                    request_context={
                        "endpoint": request.path,
                        "method": request.method,
                        "headers": dict(request.headers),
                        "remote_addr": request.remote_addr
                    }
                )

                # Handle authorization result
                if security_decision.decision != "ALLOW":
                    audit_logger.warning(
                        "ACCESS_DENIED",
                        f"Access denied: {security_decision.reason_code}",
                        {
                            "action": action,
                            "resource": resource,
                            "service": service,
                            "reason": security_decision.reason_code,
                            "endpoint": request.path
                        }
                    )
                    return create_error_response(
                        "ACCESS_DENIED",
                        f"Access denied: {security_decision.reason_code}",
                        403
                    )

                # Pass auth context to the endpoint function
                kwargs['auth_context'] = {
                    'principal': security_decision.principal,
                    'action': action,
                    'resource': resource,
                    'service': service,
                    'security_decision': security_decision
                }

                # Log successful authorization
                audit_logger.info(
                    "ACCESS_GRANTED",
                    f"Access granted to {security_decision.principal} for {action}",
                    {
                        "principal": security_decision.principal,
                        "action": action,
                        "resource": resource,
                        "service": service,
                        "endpoint": request.path
                    }
                )

                # Call the original function with auth context
                return f(*args, **kwargs)

            except Exception as e:
                logger.exception(f"Unexpected error in security decorator for {request.path}")
                audit_logger.error(
                    "SECURITY_ERROR",
                    "Unexpected security validation error",
                    {"endpoint": request.path, "error": str(e)}
                )
                return create_error_response("SECURITY_ERROR", "Security validation failed", 500)

        return decorated_function

    return decorator


# ---------------------------------------------------------------------
# API Endpoints - FULLY WIRED ✅
# ---------------------------------------------------------------------

@app.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint - FULLY WIRED ✅"""
    try:
        # Get orchestrator health
        orchestrator_health = orchestrator.get_orchestrator_health()

        return create_success_response({
            "service": "glossary-api",
            "status": "healthy",
            "integration_status": "fully_wired",
            "orchestrator": orchestrator_health
        })
    except Exception as e:
        return create_error_response("HEALTH_CHECK_ERROR", str(e), 500)


@app.route("/sync", methods=["POST"])
@require_permission(
    action="dataplex.glossaries.update",
    resource_template="projects/{project_id}/locations/{location}/glossaries/{glossary_id}",
    service="glossary"
)
def sync_glossary(auth_context: Dict[str, Any]):
    """
    Sync glossary - CRUD operations for glossaries, categories, terms, synonyms, related_terms, labels.
    FULLY WIRED - REAL ORCHESTRATOR CALLS ✅
    """
    try:
        # Extract request data
        data = extract_request_data()
        operation = data.get("operation", "full_sync")  # full_sync, incremental, etc.

        # Log API access with authenticated user context
        audit_logger.info(
            "SYNC_REQUEST",
            f"Glossary sync requested by {auth_context['principal']}",
            {
                "operation": operation,
                "principal": auth_context['principal'],
                "action": auth_context['action'],
                "resource": auth_context['resource']
            }
        )

        # Delegate to orchestrator - FULLY WIRED ✅
        result = orchestrator.sync_glossary(auth_context, data)

        audit_logger.info("SYNC_SUCCESS", "Glossary sync completed", {"operation": operation})
        return create_success_response(result, "Glossary sync completed successfully")

    except ValueError as val_err:
        audit_logger.warning("SYNC_VALIDATION_ERROR", str(val_err), {"endpoint": "/sync"})
        return create_error_response("VALIDATION_ERROR", str(val_err), 400)

    except Exception as e:
        logger.exception("Unexpected error in sync endpoint")
        audit_logger.error("SYNC_ERROR", "Unexpected sync error", {"error": str(e)})
        return create_error_response("INTERNAL_ERROR", "Internal server error", 500)


@app.route("/delete", methods=["DELETE"])
@require_permission(
    action="dataplex.glossaries.delete",
    resource_template="projects/{project_id}/locations/{location}/glossaries/{glossary_id}",
    service="glossary"
)
def delete_glossary_items(auth_context: Dict[str, Any]):
    """
    Delete glossary, category or term(s). Flag-controlled - only allowed principals can call if enabled.
    FULLY WIRED - REAL ORCHESTRATOR CALLS ✅
    """
    try:
        # Check if delete operations are enabled via configuration flag
        delete_enabled = config.get("ENABLE_DELETE_GLOSSARY", "false").lower() == "true"
        if not delete_enabled:
            audit_logger.warning(
                "DELETE_DISABLED",
                f"Delete attempt blocked - feature disabled in configuration",
                {"principal": auth_context['principal'], "config_flag": "ENABLE_DELETE_GLOSSARY"}
            )
            return create_error_response(
                "FEATURE_DISABLED",
                "Delete operations are disabled. Contact administrator to enable ENABLE_DELETE_GLOSSARY flag.",
                403
            )

        # Extract request data
        data = extract_request_data()
        delete_type = data.get("type")  # glossary, category, term
        item_id = data.get("id")
        force_delete = data.get("force", False)

        if not delete_type or not item_id:
            raise ValueError("Both 'type' and 'id' are required for delete operations")

        # Validate delete type
        valid_delete_types = ["glossary", "category", "term"]
        if delete_type not in valid_delete_types:
            raise ValueError(f"Invalid delete type. Must be one of: {valid_delete_types}")

        # Log delete request with high visibility
        audit_logger.warning(
            "DELETE_REQUEST",
            f"Delete {delete_type} requested by {auth_context['principal']}",
            {
                "type": delete_type,
                "id": item_id,
                "force": force_delete,
                "principal": auth_context['principal'],
                "resource": auth_context['resource']
            }
        )

        # Delegate to orchestrator - FULLY WIRED ✅
        result = orchestrator.delete_glossary_item(auth_context, delete_type, item_id, force_delete)

        audit_logger.warning("DELETE_SUCCESS", f"Successfully deleted {delete_type}", {"id": item_id})
        return create_success_response(result, f"{delete_type.capitalize()} deleted successfully")

    except ValueError as val_err:
        audit_logger.warning("DELETE_VALIDATION_ERROR", str(val_err), {"endpoint": "/delete"})
        return create_error_response("VALIDATION_ERROR", str(val_err), 400)

    except Exception as e:
        logger.exception("Unexpected error in delete endpoint")
        audit_logger.error("DELETE_ERROR", "Unexpected delete error", {"error": str(e)})
        return create_error_response("INTERNAL_ERROR", "Internal server error", 500)


@app.route("/search", methods=["GET", "POST"])
@require_permission(
    action="dataplex.glossaries.get",
    resource_template="projects/{project_id}/locations/{location}/glossaries/{glossary_id}",
    service="glossary"
)
def search_glossary(auth_context: Dict[str, Any]):
    """
    Search glossary, category or term(s). Results show synonyms, related terms, labels etc.
    FULLY WIRED - REAL ORCHESTRATOR CALLS ✅
    """
    try:
        # Extract search parameters (support both GET and POST)
        if request.method == "GET":
            query = request.args.get("q", "").strip()
            search_type = request.args.get("type", "all")  # all, glossary, category, term
            limit = int(request.args.get("limit", 50))
        else:
            data = extract_request_data()
            query = data.get("query", "").strip()
            search_type = data.get("type", "all")
            limit = int(data.get("limit", 50))

        if not query:
            raise ValueError("Search query 'q' or 'query' parameter is required")

        # Validate search parameters
        valid_search_types = ["all", "glossary", "category", "term"]
        if search_type not in valid_search_types:
            raise ValueError(f"Invalid search type. Must be one of: {valid_search_types}")

        if limit <= 0 or limit > 1000:
            raise ValueError("Limit must be between 1 and 1000")

        # Log search request
        audit_logger.info(
            "SEARCH_REQUEST",
            f"Search requested by {auth_context['principal']}",
            {
                "query": query,
                "type": search_type,
                "limit": limit,
                "principal": auth_context['principal']
            }
        )

        # Delegate to orchestrator - FULLY WIRED ✅
        result = orchestrator.search_glossary(auth_context, query, search_type, limit)

        audit_logger.info("SEARCH_SUCCESS", "Search completed",
                          {"query": query, "results_count": result.get("total_found", 0)})
        return create_success_response(result, "Search completed successfully")

    except ValueError as val_err:
        audit_logger.warning("SEARCH_VALIDATION_ERROR", str(val_err), {"endpoint": "/search"})
        return create_error_response("VALIDATION_ERROR", str(val_err), 400)

    except Exception as e:
        logger.exception("Unexpected error in search endpoint")
        audit_logger.error("SEARCH_ERROR", "Unexpected search error", {"error": str(e)})
        return create_error_response("INTERNAL_ERROR", "Internal server error", 500)


@app.route("/find", methods=["GET", "POST"])
@require_permission(
    action="dataplex.glossaries.get",
    resource_template="projects/{project_id}/locations/{location}/glossaries/{glossary_id}",
    service="glossary"
)
def find_linked_assets(auth_context: Dict[str, Any]):
    """
    Find linked data assets - terms linked with tables/columns.
    FULLY WIRED - REAL ORCHESTRATOR CALLS ✅
    """
    try:
        # Extract find parameters (support both GET and POST)
        if request.method == "GET":
            term_id = request.args.get("term_id", "").strip()
            asset_type = request.args.get("asset_type", "all")
        else:
            data = extract_request_data()
            term_id = data.get("term_id", "").strip()
            asset_type = data.get("asset_type", "all")

        if not term_id:
            raise ValueError("Term ID parameter 'term_id' is required")

        # Validate asset type
        valid_asset_types = ["all", "bigquery", "gcs", "dataplex", "cloud_sql"]
        if asset_type not in valid_asset_types:
            raise ValueError(f"Invalid asset type. Must be one of: {valid_asset_types}")

        # Log find request
        audit_logger.info(
            "FIND_REQUEST",
            f"Find linked assets requested by {auth_context['principal']}",
            {
                "term_id": term_id,
                "asset_type": asset_type,
                "principal": auth_context['principal']
            }
        )

        # Delegate to orchestrator - FULLY WIRED ✅
        result = orchestrator.find_linked_assets(auth_context, term_id, asset_type)

        audit_logger.info("FIND_SUCCESS", "Find completed",
                          {"term_id": term_id, "links_found": result.get("total_links", 0)})
        return create_success_response(result, "Find linked assets completed successfully")

    except ValueError as val_err:
        audit_logger.warning("FIND_VALIDATION_ERROR", str(val_err), {"endpoint": "/find"})
        return create_error_response("VALIDATION_ERROR", str(val_err), 400)

    except Exception as e:
        logger.exception("Unexpected error in find endpoint")
        audit_logger.error("FIND_ERROR", "Unexpected find error", {"error": str(e)})
        return create_error_response("INTERNAL_ERROR", "Internal server error", 500)


@app.route("/preview", methods=["POST"])
@require_permission(
    action="dataplex.glossaries.get",
    resource_template="projects/{project_id}/locations/{location}/glossaries/{glossary_id}",
    service="glossary"
)
def preview_csv(auth_context: Dict[str, Any]):
    """
    Preview CSV content analysis without creating anything.
    FULLY WIRED - REAL ORCHESTRATOR CALLS ✅
    """
    try:
        # Extract CSV content
        data = extract_request_data()
        csv_content = data.get("csv_content", "")

        if not csv_content:
            raise ValueError("CSV content is required")

        # Log preview request
        audit_logger.info(
            "PREVIEW_REQUEST",
            f"CSV preview requested by {auth_context['principal']}",
            {
                "content_length": len(csv_content),
                "principal": auth_context['principal']
            }
        )

        # Delegate to orchestrator - FULLY WIRED ✅
        result = orchestrator.get_relationship_preview(csv_content)

        audit_logger.info("PREVIEW_SUCCESS", "CSV preview completed")
        return create_success_response(result, "CSV preview completed successfully")

    except ValueError as val_err:
        audit_logger.warning("PREVIEW_VALIDATION_ERROR", str(val_err), {"endpoint": "/preview"})
        return create_error_response("VALIDATION_ERROR", str(val_err), 400)

    except Exception as e:
        logger.exception("Unexpected error in preview endpoint")
        audit_logger.error("PREVIEW_ERROR", "Unexpected preview error", {"error": str(e)})
        return create_error_response("INTERNAL_ERROR", "Internal server error", 500)


# ---------------------------------------------------------------------
# Error Handlers
# ---------------------------------------------------------------------

@app.errorhandler(404)
def not_found(error):
    """Handle 404 errors."""
    return create_error_response("NOT_FOUND", "Endpoint not found", 404)


@app.errorhandler(405)
def method_not_allowed(error):
    """Handle 405 errors."""
    return create_error_response("METHOD_NOT_ALLOWED", "Method not allowed", 405)


@app.errorhandler(500)
def internal_error(error):
    """Handle 500 errors."""
    logger.exception("Internal server error")
    return create_error_response("INTERNAL_ERROR", "Internal server error", 500)


# ---------------------------------------------------------------------
# Main Application Entry Point
# ---------------------------------------------------------------------

if __name__ == "__main__":
    try:
        port = int(config.get("API_PORT", 8080))
        debug = config.get("FLASK_DEBUG", "false").lower() == "true"

        logger.info(f"Starting Glossary API on port {port} (debug={debug})")
        app.run(host="0.0.0.0", port=port, debug=debug)

    except Exception as e:
        logger.error(f"Failed to start Glossary API: {e}")
        raise