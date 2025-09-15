""" common/config/auth_config.py - ENTERPRISE SCALE [2025-09-13]
Authentication and client utilities for enterprise-scale Dataplex governance.
Supports multi-cloud data sources and comprehensive GCP service integration.
"""

import os
from typing import Optional, Dict, Any, Union

# Google authentication and core libs
from google.auth import default
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests
from google.oauth2 import id_token

# Dataplex ecosystem (primary governance platform)
from google.cloud import dataplex_v1
from googleapiclient.discovery import build

# Multi-service data platform clients
from google.cloud import bigquery
from google.cloud import storage
from google.cloud import spanner
from google.cloud import bigtable
from google.cloud import pubsub_v1
from google.cloud.sql import connector

# Policy and taxonomyintegration services (still needed for access control)
from google.cloud import datacatalog_v1  # For policy tags until full migration
from google.api_core.exceptions import GoogleAPIError

# Try to import your project's config & logging helpers; provide safe fallbacks
try:
    from common.config.common_config import load_and_validate_config
    from common.config.logging_config import setup_logger
except Exception:
    # fallback implementations for local testing
    def load_and_validate_config():
        return {
            "PROJECT_ID": os.environ.get("PROJECT_ID", ""),
            "SECURITY_AUDIENCE": os.environ.get("SECURITY_AUDIENCE", ""),
            "DATAPLEX_LAKE": os.environ.get("DATAPLEX_LAKE", "governance-lake"),
            "DATAPLEX_ZONE": os.environ.get("DATAPLEX_ZONE", "raw-zone"),
            "TAXONOMY_ID": os.environ.get("TAXONOMY_ID", "data-classification"),
            "LOCATION": os.environ.get("LOCATION", "us-central1")
        }

    def setup_logger(name: Optional[str] = None):
        import logging
        logger = logging.getLogger(name or "auth_config")
        if not logger.handlers:
            h = logging.StreamHandler()
            fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            h.setFormatter(fmt)
            logger.addHandler(h)
        logger.setLevel(logging.DEBUG)
        return logger

# logger & config
logger = setup_logger("auth_config")
CONFIG = load_and_validate_config()
PROJECT_ID = CONFIG.get("PROJECT_ID")
DATAPLEX_LAKE = CONFIG.get("DATAPLEX_LAKE")
DATAPLEX_ZONE = CONFIG.get("DATAPLEX_ZONE")
TAXONOMY_ID = CONFIG.get("TAXONOMY_ID")
LOCATION = CONFIG.get("LOCATION", "us-central1")
DEFAULT_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


# --------------------------
# Exceptions (exports)
# --------------------------
class TokenValidationError(Exception):
    """Raised when ID token validation fails (explicit export expected by callers)."""
class AuthenticationError(Exception):
    """Raised when authentication fails (keeps older naming compatibility)."""
class AuthorizationError(Exception):
    """Raised when authorization fails (keeps older naming compatibility)."""


# --------------------------
# GCP Credential Utilities
# --------------------------
def get_gcp_creds():
    """
    Obtain GCP credentials using application default credentials (ADC).
    Supports enterprise-scale authentication across all GCP services.
    """
    try:
        logger.debug("Obtaining ADC with scopes: %s", DEFAULT_SCOPES)
        creds, project = default(scopes=DEFAULT_SCOPES)
        logger.info("GCP credentials obtained (project=%s).", project)
        return creds
    except GoogleAuthError as ge:
        logger.exception("GCP authentication error: %s", ge)
        raise
    except Exception as e:
        logger.exception("Unexpected error obtaining GCP credentials: %s", e)
        raise


# --------------------------
# Helper: extract bearer token from a request-like object
# --------------------------
def _extract_bearer_token(req) -> Optional[str]:
    """
    Extract Bearer token from an HTTP request object (Flask request or WSGI environ).
    Returns None if no bearer token present.
    """
    try:
        # Flask-style header access
        auth_header = req.headers.get("Authorization", "")
    except Exception:
        # fallback: WSGI environ
        auth_header = getattr(req, "environ", {}).get("HTTP_AUTHORIZATION", "") if hasattr(req, "environ") else ""
    if not auth_header or not isinstance(auth_header, str):
        return None
    if not auth_header.startswith("Bearer "):
        return None
    return auth_header.split(" ", 1)[1].strip()


# --------------------------
# Token Validation
# --------------------------
def validate_token(token: str, audience: str) -> Dict[str, Any]:
    """
    Validates a Google OAuth2 ID token and verifies the audience.
    Enterprise-grade token validation for multi-service access.

    Raises:
        TokenValidationError (preferred/explicit)
        AuthenticationError (compatibility)
    """
    if not token:
        logger.warning("validate_token called with empty token.")
        raise TokenValidationError("No token provided")

    if not audience:
        logger.warning("validate_token called without an audience value.")
        raise TokenValidationError("Audience is required for token validation")

    try:
        request = requests.Request()
        # id_token.verify_oauth2_token raises ValueError for invalid tokens
        id_info = id_token.verify_oauth2_token(token, request, audience)
        if not id_info:
            raise TokenValidationError("Invalid token: verification returned no claims")

        # Defensive audience check
        token_aud = id_info.get("aud")
        if token_aud != audience:
            raise TokenValidationError(f"Invalid token audience: expected {audience}, got {token_aud}")

        logger.debug("Token validated: sub=%s, email=%s", id_info.get("sub"), id_info.get("email"))
        return id_info
    except ValueError as ve:
        logger.warning("Token verification failed (ValueError): %s", ve)
        raise TokenValidationError(str(ve))
    except GoogleAuthError as gae:
        logger.exception("Token verification library error: %s", gae)
        raise AuthenticationError(str(gae))
    except TokenValidationError:
        raise
    except Exception as e:
        logger.exception("Unexpected error during token validation: %s", e)
        raise TokenValidationError(str(e))


# --------------------------
# Dataplex Service Clients (Primary Governance Platform)
# --------------------------
def get_dataplex_service(creds=None):
    """
    Build Dataplex service client for lakes, zones, and glossary operations.
    This is the PRIMARY governance service for enterprise-scale data management.

    Returns: GoogleAPI service object for Dataplex operations
    """
    try:
        if creds is None:
            creds = get_gcp_creds()
        logger.debug("Building Dataplex service client for governance operations...")

        # Use googleapiclient for lakes, zones, glossaries (resource-level operations)
        client = build("dataplex", "v1", credentials=creds)

        logger.info("Dataplex service client ready for enterprise governance.")
        return client
    except Exception as e:
        logger.exception("Failed to build Dataplex service client: %s", e)
        raise


def get_dataplex_catalog_client(creds=None):
    """
    Build Dataplex Universal Catalog client for entries, aspects, and metadata.
    This handles the metadata layer of the governance platform.

    Returns: CatalogServiceClient for entry and aspect operations
    """
    try:
        if creds is None:
            creds = get_gcp_creds()
        logger.debug("Building Dataplex Catalog client for metadata operations...")

        # Use gRPC client for catalog operations (entries, aspects)
        client = dataplex_v1.CatalogServiceClient(credentials=creds)

        logger.info("Dataplex Catalog client ready for metadata management.")
        return client
    except Exception as e:
        logger.exception("Failed to build Dataplex Catalog client: %s", e)
        raise
# --------------------------
# BQ
# --------------------------
def get_bigquery_client(project_id: Optional[str] = None, creds=None):
    """Get BigQuery client for analytics operations."""
    try:
        effective_project = project_id or PROJECT_ID
        if creds is None:
            creds = get_gcp_creds()
        client = bigquery.Client(project=effective_project, credentials=creds)
        logger.info("BigQuery client initialized for project: %s", effective_project)
        return client
    except Exception as e:
        logger.exception("Failed to initialize BigQuery client: %s", e)
        raise


# --------------------------
# gcs
# --------------------------
def get_storage_client(project_id: Optional[str] = None, creds=None):
    """Get Cloud Storage client for data lake operations."""
    try:
        effective_project = project_id or PROJECT_ID
        if creds is None:
            creds = get_gcp_creds()
        client = storage.Client(project=effective_project, credentials=creds)
        logger.info("Storage client initialized for project: %s", effective_project)
        return client
    except GoogleAPIError as gae:
        logger.exception("GCS API error initializing storage client: %s", gae)
        raise
    except Exception as e:
        logger.exception("Unexpected error initializing storage client: %s", e)
        raise

# --------------------------
# C SQL
# --------------------------
def get_cloudsql_connector():
    """Get Cloud SQL connector for database connections."""
    try:
        logger.info("Cloud SQL connector ready for database connections")
        return connector
    except Exception as e:
        logger.exception("Failed to initialize Cloud SQL connector: %s", e)
        raise

# --------------------------
# Policy tags
# --------------------------
def get_policy_tag_client(creds=None):
    """Get Policy Tag Manager client for access control (transitional)."""
    try:
        if creds is None:
            creds = get_gcp_creds()
        client = datacatalog_v1.PolicyTagManagerClient(credentials=creds)
        logger.info("Policy Tag Manager client initialized")
        return client
    except Exception as e:
        logger.exception("Failed to initialize Policy Tag Manager client: %s", e)
        raise


# --------------------------
# Enterprise Configuration Helpers
# --------------------------
def get_dataplex_config() -> Dict[str, str]:
    """
    Get enterprise Dataplex configuration from environment/config.
    Returns configuration for lakes, zones, taxonomies, etc.
    """
    config = {
        "project_id": PROJECT_ID,
        "location": LOCATION,
        "lake_name": DATAPLEX_LAKE,
        "zone_name": DATAPLEX_ZONE,
        "taxonomy_id": TAXONOMY_ID,
        "lake_full_name": f"projects/{PROJECT_ID}/locations/{LOCATION}/lakes/{DATAPLEX_LAKE}",
        "zone_full_name": f"projects/{PROJECT_ID}/locations/{LOCATION}/lakes/{DATAPLEX_LAKE}/zones/{DATAPLEX_ZONE}",
        "taxonomy_full_name": f"projects/{PROJECT_ID}/locations/{LOCATION}/taxonomies/{TAXONOMY_ID}"
    }
    logger.debug("Dataplex configuration loaded: %s", {k: v for k, v in config.items() if k != 'project_id'})
    return config


def validate_enterprise_config() -> bool:
    """
    Validate that all required enterprise configuration is present.
    Returns: True if configuration is valid for enterprise deployment
    """
    required_configs = ["PROJECT_ID", "DATAPLEX_LAKE", "DATAPLEX_ZONE", "TAXONOMY_ID", "LOCATION"]
    missing_configs = []
    for config_name in required_configs:
        value = CONFIG.get(config_name)
        if not value:
            missing_configs.append(config_name)
    if missing_configs:
        logger.error("Missing required enterprise configuration: %s", missing_configs)
        return False
    logger.info("✓ Enterprise configuration validation passed")
    return True
