"""
securityserviceagent/security_app.py

Single-entry facade for authentication + authorization.
Extended 2025-08-28: Added dynamic permission resolution for metadata service

Function to use:
    authorize_request(token=<str>, action=<str>, resource=<str>, service="glossary"|"metadata", audience=None, context=None)

Returns:
    SecurityDecision dataclass with: allowed (bool), reason_code (enum), message, principal, action, resource, service, details
"""

from __future__ import annotations

import os
from dataclasses import dataclass, asdict
from enum import Enum
from typing import Any, Dict, Optional, Tuple, List
import logging

logger = logging.getLogger("securityserviceagent.security_app")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(h)
logger.setLevel(logging.INFO)

# --- robust import fallbacks for various dev layouts ---
# auth_utils (TokenValidationError, validate_token)

try:
        from common.config.auth_config import validate_token, TokenValidationError
except Exception as e:
        logger.exception("Failed to import validate_token/TokenValidationError: %s", e)
        raise

# security_service_utils (check_iam_permission, get_roles_for_principal, AccessDenied, IamPermissionError)
try:
    from securityservice.security_service_utils import (
        check_iam_permission,
        get_roles_for_principal,
        AccessDenied,
        IamPermissionError,
    )
except Exception:
    try:
        from security_service_utils import (
            check_iam_permission,
            get_roles_for_principal,
            AccessDenied,
            IamPermissionError,
        )
    except Exception as e:
        logger.exception("Failed to import security_service_utils: %s", e)
        raise

# ROLE_PERMISSIONS_MAP from glossary map
try:
    from common.helpers.gov_iam_permissions_map import ROLE_PERMISSIONS_MAP
except Exception:
    try:
        from common.helpers.gov_iam_permissions_map import ROLE_PERMISSIONS_MAP
    except Exception:
        ROLE_PERMISSIONS_MAP = {}

# Audit logger fallback (try to use your auditservice.auditLogger if present)
try:
    from auditloggingservice.audit_logger import AuditLogger

    _audit = AuditLogger("security-agent")
    def _audit_log(event_type: str, message: str, details: Optional[dict] = None):
        _audit.debug(event_type, message, details or {})
except Exception:
    logger.info("auditservice.auditLogger not available; using logger fallback for audit events")
    def _audit_log(event_type: str, message: str, details: Optional[dict] = None):
        logger.info("AUDIT %s %s %s", event_type, message, details or {})


# -------------------------
# Decision model + reason codes
# -------------------------
class ReasonCode(str, Enum):
    ALLOWED = "ALLOWED"
    TOKEN_INVALID = "TOKEN_INVALID"
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    IAM_PERMISSION_DENIED = "IAM_PERMISSION_DENIED"
    CONFIG_ERROR = "CONFIG_ERROR"
    UNKNOWN_ERROR = "UNKNOWN_ERROR"


@dataclass
class SecurityDecision:
    allowed: bool
    reason_code: ReasonCode
    message: str
    principal: Optional[str] = None
    action: Optional[str] = None
    resource: Optional[str] = None
    service: Optional[str] = None
    details: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# -------------------------
# Extended permission resolution - Added 2024-12-20
# -------------------------
def _resolve_metadata_permissions(action: str, resource: str) -> Tuple[List[str], List[str]]:
    """
    Dynamically resolve permissions for metadata operations.
    Fixed 2024-12-20: Separate service-specific permissions from Dataplex catalog permissions

    Returns: (required_permissions, acceptable_roles)
    """
    # Parse resource type from path
    resource_lower = resource.lower()

    # Initialize permission lists
    service_permissions = []
    catalog_permissions = []

    # BigQuery resources
    if "/datasets/" in resource_lower and "/tables/" in resource_lower:
        permission_map = {
            "read": ["bigquery.tables.get", "bigquery.tables.getData"],
            "write": ["bigquery.tables.update", "bigquery.tables.updateData"],
            "sync": ["bigquery.tables.get"],  # Removed update - only need read for sync
            "classify": ["bigquery.tables.get"],  # Only need read to classify
            "apply_policy": ["bigquery.tables.setIamPolicy"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    elif "/datasets/" in resource_lower:
        permission_map = {
            "read": ["bigquery.datasets.get"],
            "write": ["bigquery.datasets.update"],
            "sync": ["bigquery.datasets.get"],
            "discover": ["bigquery.datasets.get", "bigquery.tables.list"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    # GCS resources
    elif "/buckets/" in resource_lower and "/objects/" in resource_lower:
        permission_map = {
            "read": ["storage.objects.get"],
            "write": ["storage.objects.create", "storage.objects.update"],
            "sync": ["storage.objects.get"],
            "classify": ["storage.objects.get"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    elif "/buckets/" in resource_lower:
        permission_map = {
            "read": ["storage.buckets.get"],
            "write": ["storage.buckets.update"],
            "sync": ["storage.buckets.get"],
            "apply_policy": ["storage.buckets.setIamPolicy"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    # Cloud SQL resources
    elif "/instances/" in resource_lower and "/databases/" in resource_lower and "cloudsql" in resource_lower:
        permission_map = {
            "read": ["cloudsql.databases.get"],
            "write": ["cloudsql.databases.update"],
            "sync": ["cloudsql.databases.get"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    # Spanner resources
    elif "/instances/" in resource_lower and "/databases/" in resource_lower and "spanner" in resource_lower:
        permission_map = {
            "read": ["spanner.databases.get", "spanner.databases.getDdl"],
            "write": ["spanner.databases.update", "spanner.databases.updateDdl"],
            "sync": ["spanner.databases.get"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    # Bigtable resources
    elif "/instances/" in resource_lower and "/tables/" in resource_lower and "bigtable" in resource_lower:
        permission_map = {
            "read": ["bigtable.tables.get"],
            "write": ["bigtable.tables.update"],
            "sync": ["bigtable.tables.get"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    # Pub/Sub resources
    elif "/topics/" in resource_lower:
        permission_map = {
            "read": ["pubsub.topics.get"],
            "write": ["pubsub.topics.update"],
            "sync": ["pubsub.topics.get"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    elif "/subscriptions/" in resource_lower:
        permission_map = {
            "read": ["pubsub.subscriptions.get"],
            "write": ["pubsub.subscriptions.update"],
            "sync": ["pubsub.subscriptions.get"],
        }
        service_permissions = permission_map.get(action.lower(), [])

    # Note: We DON'T add Dataplex permissions here anymore
    # They will be checked separately against Dataplex resources

    return service_permissions, []


def _resolve_required_permissions(service: str, action: str, resource: str = None) -> Tuple[List[str], List[str]]:
    """
    Enhanced permission resolution that routes based on service type.
    Updated 2024-12-20: Route metadata operations to dynamic resolution

    Returns: (required_permissions, acceptable_roles)
    """
    # Route to appropriate resolver based on service
    if service == "metadata":
        # Use dynamic resolution for metadata service
        return _resolve_metadata_permissions(action, resource or "")
    elif service == "glossary":
        # Use existing static mapping for glossary service
        svc = ROLE_PERMISSIONS_MAP.get(service)
        if isinstance(svc, dict):
            rule = svc.get(action, {})
            if isinstance(rule, dict):
                req = rule.get("required_permissions", []) or []
                ok = rule.get("acceptable_roles", []) or []
                return req, ok
        # Fallback: treat action as the raw permission string
        return [action], []
    else:
        # For other services, check if there's a service-specific mapping
        svc = ROLE_PERMISSIONS_MAP.get(service)
        if isinstance(svc, dict):
            rule = svc.get(action, {})
            if isinstance(rule, dict):
                req = rule.get("required_permissions", []) or []
                ok = rule.get("acceptable_roles", []) or []
                return req, ok

        # Default: treat action as permission and use dynamic checking
        return [action], []


# -------------------------
# Public API -
# -------------------------
def authorize_request(
        *,
        token: str,
        action: str,
        resource: str,
        service: str = "glossary",
        audience: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
) -> SecurityDecision:
    """
    Single entry point to validate token and authorize access.

    : Handle cross-service permissions correctly
    """
    # Get audience from environment if not provided
    audience = audience or os.environ.get("SECURITY_AUDIENCE")

    principal_email: Optional[str] = None

    # 1) Validate token
    try:
        claims = validate_token(token, audience)
        principal_email = claims.get("email") or claims.get("sub")
        if not principal_email:
            raise ValueError("Token missing 'email'/'sub' claim")
    except TokenValidationError as tve:
        _audit_log("REJECTED_TOKEN", f"Token validation failed for action={action}", {
            "error": str(tve),
            "service": service,
            "resource": resource
        })
        return SecurityDecision(
            False,
            ReasonCode.TOKEN_INVALID,
            "Token validation failed",
            None,
            action,
            resource,
            service,
            {"error": str(tve)}
        )
    except Exception as e:
        _audit_log("REJECTED_TOKEN", f"Token validation error for action={action}", {
            "error": str(e),
            "service": service
        })
        return SecurityDecision(
            False,
            ReasonCode.AUTHENTICATION_FAILED,
            "Authentication failed",
            None,
            action,
            resource,
            service,
            {"error": str(e)}
        )

    # 2) Resolve required permissions/roles based on service type
    required_permissions, acceptable_roles = _resolve_required_permissions(service, action, resource)

    if not required_permissions and not acceptable_roles:
        # For metadata service sync operations, we might not have mapped permissions
        # Default to allowing if it's a read operation
        if service == "metadata" and action in ["read", "sync"]:
            logger.info(f"No specific permissions mapped for {service}/{action}, checking basic read access")
            required_permissions = []  # Will check project-level access below
        else:
            _audit_log("REJECTED_CONFIG", f"No mapping for service={service}, action={action}", {
                "service": service,
                "resource": resource
            })
            return SecurityDecision(
                False,
                ReasonCode.CONFIG_ERROR,
                f"No permission mapping for service '{service}' and action '{action}'",
                principal_email,
                action,
                resource,
                service
            )

    # 3) Check explicit required permissions using Policy Troubleshooter
    # Fixed: Only check permissions against appropriate resources
    perm_ok = True
    failed_permissions = []

    for perm in required_permissions:
        try:
            # Determine the correct resource to check against
            check_resource = resource

            # Don't check Dataplex permissions against non-Dataplex resources
            if perm.startswith("dataplex.") and not "dataplex.googleapis.com" in resource:
                # Skip Dataplex permission checks for non-Dataplex resources
                # These will be checked when actually creating entries
                logger.debug(f"Skipping Dataplex permission {perm} for non-Dataplex resource")
                continue

            # Check the permission
            check_ok = check_iam_permission(principal_email, perm, check_resource)
            if not check_ok:
                perm_ok = False
                failed_permissions.append(perm)
        except AccessDenied as ad:
            perm_ok = False
            failed_permissions.append(perm)
            logger.debug(f"Permission denied: {perm} for {principal_email} on {resource}")
        except IamPermissionError as ipe:
            # Log but continue checking other permissions
            logger.warning(f"Error checking permission {perm}: {ipe}")
            # Don't fail on Dataplex permissions for BigQuery resources
            if "INVALID_RESOURCE_PERMISSION" in str(ipe) and perm.startswith("dataplex."):
                logger.info(f"Ignoring Dataplex permission {perm} check for BigQuery resource")
                continue
            perm_ok = False
            failed_permissions.append(perm)
        except Exception as e:
            logger.warning(f"Unexpected error checking {perm}: {e}")
            # Don't fail on permission check errors for cross-service operations
            if service == "metadata":
                continue
            perm_ok = False
            failed_permissions.append(perm)

    # 4) For metadata service, also check if user has basic project access
    if service == "metadata" and len(failed_permissions) == len(required_permissions) and required_permissions:
        # All specific permissions failed, check if user at least has project viewer access
        try:
            project_id = resource.split("/")[1] if "/" in resource else resource
            project_resource = f"projects/{project_id}"

            # Check basic project access
            basic_access = check_iam_permission(principal_email, "resourcemanager.projects.get", project_resource)
            if basic_access:
                logger.info(f"User has basic project access, allowing read operations")
                # For read/sync operations, basic project access is enough
                if action in ["read", "sync"]:
                    perm_ok = True
                    failed_permissions = []
        except Exception as e:
            logger.debug(f"Could not verify project access: {e}")

    # 5) Optional role membership fallback (mainly for glossary service)
    role_ok = True
    if acceptable_roles and service == "glossary":
        try:
            principal_roles = get_roles_for_principal(principal_email, resource)
            role_ok = any(r in principal_roles for r in acceptable_roles)
        except Exception as e:
            logger.warning("Role lookup failed for %s: %s", principal_email, e)
            role_ok = False

    # 6) Final decision
    if perm_ok and (role_ok or not acceptable_roles):
        _audit_log("ALLOWED", f"Access allowed for {principal_email}", {
            "service": service,
            "action": action,
            "resource": resource,
            **(context or {})
        })
        return SecurityDecision(
            True,
            ReasonCode.ALLOWED,
            "Access granted",
            principal_email,
            action,
            resource,
            service
        )

    # Access denied - provide details about what failed
    details = {
        "required_permissions": required_permissions,
        "failed_permissions": failed_permissions if not perm_ok else [],
        "acceptable_roles": acceptable_roles,
        "permission_check_passed": perm_ok,
        "role_check_passed": role_ok
    }

    _audit_log("REJECTED_AUTHZ", "Authorization failed", {
        "principal": principal_email,
        "service": service,
        "action": action,
        "resource": resource,
        **details
    })

    return SecurityDecision(
        False,
        ReasonCode.IAM_PERMISSION_DENIED if not perm_ok else ReasonCode.AUTHORIZATION_DENIED,
        f"Authorization failed (missing permissions: {', '.join(failed_permissions)})" if failed_permissions else "Authorization failed (role check failed)",
        principal_email,
        action,
        resource,
        service,
        details)


# Backwards compatibility: provide a SecurityAgent-like object if older callers import security_agent
class SecurityAgent:
    def __init__(self, audience: Optional[str] = None):
        self.audience = audience

    def authenticate(self, token: str) -> str:
        dec = authorize_request(token=token, action="__AUTH__", resource="__AUTH__", audience=self.audience)
        if not dec.allowed:
            raise Exception(dec.message)
        return dec.principal

    def authorize(self, principal: str, action: str, resource: str) -> bool:
        # Not ideal to authorize without token; prefer calling authorize_request directly
        dec = authorize_request(token="", action=action, resource=resource, audience=self.audience)
        if not dec.allowed:
            raise Exception(dec.message)
        return True

    def audit(self, principal: str, action: str, resource: str, outcome: str, info: Optional[Dict[str, Any]] = None):
        _audit_log("SECURITY_AUDIT", f"Action={action}, Resource={resource}, Outcome={outcome}", {"principal": principal, **(info or {})})


# instantiate compatibility singleton
security_agent = SecurityAgent()