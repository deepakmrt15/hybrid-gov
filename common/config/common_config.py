# common/util/config_utils.py - ENTERPRISE SCALE [2025-09-13]

"""
Enterprise Configuration Management for Dataplex Governance Platform
Supports:
- Multi-environment configuration (dev, staging, prod)
- Dataplex lakes, zones, and asset management
- Taxonomy and policy tag configuration
- Multi-service data platform settings
- Security and compliance configuration
"""

import os
from dotenv import load_dotenv
from typing import Dict, List, Optional, Any
from common.config.logging_config import setup_logger

# Load .env automatically for local/dev environments
load_dotenv()
# Module-level logger
logger = setup_logger("common_config")
# Environment detection
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").lower()
# Core required environment variables for enterprise deployment
CORE_REQUIRED_VARS = [
    "PROJECT_ID",
    "LOCATION",
    "SECURITY_AUDIENCE"
]
# Dataplex-specific required variables
DATAPLEX_REQUIRED_VARS = [
    "DATAPLEX_LAKE",
    "DATAPLEX_ZONE",
    "GLOSSARY_ID",
    "TAXONOMY_ID"
]
# Service-specific configuration variables
SERVICE_CONFIG_VARS = [
    "GCS_BUCKET_NAME",
    "GCS_CSV_FILE",
    "HASH_FILE",
    "ENABLE_ENHANCED_GLOSSARY_FEATURES"
]

# Enterprise governance variables
GOVERNANCE_CONFIG_VARS = [
    "ENABLE_DELETE_GLOSSARY",
    "ENABLE_COLUMN_LEVEL_SECURITY",
    "ENABLE_DATA_MASKING",
    "ENABLE_ENCRYPTION",
    "DEFAULT_RETENTION_PERIOD",
    "AUDIT_LOG_LEVEL"
]
# All required variables combined
ALL_REQUIRED_VARS = CORE_REQUIRED_VARS + DATAPLEX_REQUIRED_VARS + SERVICE_CONFIG_VARS + GOVERNANCE_CONFIG_VARS

"""
Loads environment variables for enterprise-scale Dataplex deployment.
Supports multiple environments and comprehensive validation.

Returns:
    dict: Complete configuration for enterprise governance platform
Raises:
    EnvironmentError: If required variables are missing
    RuntimeError: For unexpected failures during loading
"""
def load_and_validate_config() -> Dict[str, str]:

    try:
        logger.debug(f"Loading enterprise configuration for environment: {ENVIRONMENT}")

        # Environment-specific defaults
        defaults = get_environment_defaults()

        # Load all configuration variables
        config = {}

        # Load core variables
        for var in CORE_REQUIRED_VARS:
            config[var] = os.getenv(var, defaults.get(var))

        # Load Dataplex-specific variables
        for var in DATAPLEX_REQUIRED_VARS:
            config[var] = os.getenv(var, defaults.get(var))

        # Load service configuration
        for var in SERVICE_CONFIG_VARS:
            config[var] = os.getenv(var, defaults.get(var))

        # Load governance configuration
        for var in GOVERNANCE_CONFIG_VARS:
            config[var] = os.getenv(var, defaults.get(var))

        # Add computed/derived configuration
        config.update(get_computed_config(config))

        # Validate required variables
        validate_configuration(config)

        # Log configuration summary (without sensitive data)
        log_configuration_summary(config)

        logger.info("✓ Enterprise configuration loaded and validated successfully.")
        return config

    except EnvironmentError as ee:
        logger.error(f"Configuration validation error: {ee}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error loading configuration: {e}")
        raise RuntimeError(f"Configuration loading/validation failed: {e}")


def get_environment_defaults() -> Dict[str, str]:
    """
    Get environment-specific default values for configuration.

    Returns:
        dict: Default values based on current environment
    """
    base_defaults = {
        "LOCATION": "us-central1",
        "HASH_FILE": "glossary_sync_hash.txt",
        "ENABLE_ENHANCED_GLOSSARY_FEATURES": "true",
        "ENABLE_DELETE_GLOSSARY": "false",
        "ENABLE_COLUMN_LEVEL_SECURITY": "true",
        "ENABLE_DATA_MASKING": "true",
        "ENABLE_ENCRYPTION": "true",
        "DEFAULT_RETENTION_PERIOD": "7_years",
        "AUDIT_LOG_LEVEL": "INFO"
    }

    if ENVIRONMENT == "development":
        dev_defaults = {
            "DATAPLEX_LAKE": "gov_lake",
            "DATAPLEX_ZONE": "dev-raw-zone",
            "GLOSSARY_ID": "central-glossary",
            "TAXONOMY_ID": "dev-data-classification",
            "GCS_BUCKET_NAME": "diagnostics-glossary-bucket",
            "GCS_CSV_FILE": "full_glossary_data.csv",
            "ENABLE_DELETE_GLOSSARY": "false",  # Allow deletion in dev
            "AUDIT_LOG_LEVEL": "DEBUG"
        }
        base_defaults.update(dev_defaults)

    elif ENVIRONMENT == "staging":
        staging_defaults = {
            "DATAPLEX_LAKE": "staging-governance-lake",
            "DATAPLEX_ZONE": "staging-raw-zone",
            "GLOSSARY_ID": "staging-healthcare-glossary",
            "TAXONOMY_ID": "staging-data-classification",
            "GCS_BUCKET_NAME": "staging-governance-data",
            "GCS_CSV_FILE": "glossaries/healthcare_terms.csv",
            "AUDIT_LOG_LEVEL": "INFO"
        }
        base_defaults.update(staging_defaults)

    elif ENVIRONMENT == "production":
        prod_defaults = {
            "DATAPLEX_LAKE": "prod-governance-lake",
            "DATAPLEX_ZONE": "prod-raw-zone",
            "GLOSSARY_ID": "healthcare-glossary",
            "TAXONOMY_ID": "data-classification",
            "GCS_BUCKET_NAME": "prod-governance-data",
            "GCS_CSV_FILE": "glossaries/healthcare_terms.csv",
            "ENABLE_DELETE_GLOSSARY": "false",  # Strict security in prod
            "AUDIT_LOG_LEVEL": "WARN"
        }
        base_defaults.update(prod_defaults)

    return base_defaults


def get_computed_config(base_config: Dict[str, str]) -> Dict[str, str]:
    """
    Generate computed/derived configuration values from base configuration.
    Args:
        base_config: Base configuration dictionary
    Returns:
        dict: Additional computed configuration values
    """
    project_id = base_config.get("PROJECT_ID")
    location = base_config.get("LOCATION")
    lake_name = base_config.get("DATAPLEX_LAKE")
    zone_name = base_config.get("DATAPLEX_ZONE")
    glossary_id = base_config.get("GLOSSARY_ID")
    taxonomy_id = base_config.get("TAXONOMY_ID")

    computed = {
        # Dataplex resource full names
        "DATAPLEX_LAKE_FULL_NAME": f"projects/{project_id}/locations/{location}/lakes/{lake_name}",
        "DATAPLEX_ZONE_FULL_NAME": f"projects/{project_id}/locations/{location}/lakes/{lake_name}/zones/{zone_name}",
        "GLOSSARY_FULL_NAME": f"projects/{project_id}/locations/{location}/glossaries/{glossary_id}",
        "TAXONOMY_FULL_NAME": f"projects/{project_id}/locations/{location}/taxonomies/{taxonomy_id}",

        # Entry groups and aspects
        "DEFAULT_ENTRY_GROUP": "central-governance",
        "ENTRY_GROUP_FULL_NAME": f"projects/{project_id}/locations/{location}/entryGroups/central-governance",

        # Aspect types (system and custom)
        "DATA_CLASSIFICATION_ASPECT_TYPE": f"projects/{project_id}/locations/{location}/aspectTypes/data_classification",
        "COMPLIANCE_ASPECT_TYPE": f"projects/{project_id}/locations/{location}/aspectTypes/compliance",
        "BUSINESS_METADATA_ASPECT_TYPE": f"projects/{project_id}/locations/{location}/aspectTypes/business_metadata",

        # Policy tag paths
        "PHI_POLICY_TAG": f"projects/{project_id}/locations/{location}/taxonomies/{taxonomy_id}/policyTags/phi",
        "PII_POLICY_TAG": f"projects/{project_id}/locations/{location}/taxonomies/{taxonomy_id}/policyTags/pii",
        "CONFIDENTIAL_POLICY_TAG": f"projects/{project_id}/locations/{location}/taxonomies/{taxonomy_id}/policyTags/confidential",

        # Environment and deployment info
        "ENVIRONMENT": ENVIRONMENT,
        "DEPLOYMENT_TIMESTAMP": os.getenv("DEPLOYMENT_TIMESTAMP", ""),
        "VERSION": os.getenv("VERSION", "1.0.0")
    }

    return computed


def validate_configuration(config: Dict[str, str]) -> None:
    """
    Validate that all required configuration is present and valid.

    Args:
        config: Configuration dictionary to validate

    Raises:
        EnvironmentError: If validation fails
    """
    # Check for missing required variables
    missing = []
    for var in CORE_REQUIRED_VARS + DATAPLEX_REQUIRED_VARS:
        if not config.get(var):
            missing.append(var)

    if missing:
        raise EnvironmentError(f"Missing required environment variables: {', '.join(missing)}")

    # Validate specific configuration values
    validation_errors = []

    # Validate location format
    location = config.get("LOCATION", "")
    if location and not _is_valid_location(location):
        validation_errors.append(f"Invalid LOCATION format: {location}")

    # Validate boolean configurations
    boolean_configs = [
        "ENABLE_ENHANCED_GLOSSARY_FEATURES",
        "ENABLE_DELETE_GLOSSARY",
        "ENABLE_COLUMN_LEVEL_SECURITY",
        "ENABLE_DATA_MASKING",
        "ENABLE_ENCRYPTION"
    ]

    for bool_config in boolean_configs:
        value = config.get(bool_config, "").lower()
        if value and value not in ("true", "false", "1", "0", "yes", "no"):
            validation_errors.append(f"Invalid boolean value for {bool_config}: {value}")

    # Validate audit log level
    audit_level = config.get("AUDIT_LOG_LEVEL", "")
    valid_levels = ["DEBUG", "INFO", "WARN", "ERROR", "CRITICAL"]
    if audit_level and audit_level not in valid_levels:
        validation_errors.append(f"Invalid AUDIT_LOG_LEVEL: {audit_level}. Must be one of: {valid_levels}")

    # Validate resource naming conventions (must be lowercase, alphanumeric with hyphens)
    resource_names = ["DATAPLEX_LAKE", "DATAPLEX_ZONE", "GLOSSARY_ID", "TAXONOMY_ID"]
    for resource_name in resource_names:
        value = config.get(resource_name, "")
        if value and not _is_valid_resource_name(value):
            validation_errors.append(
                f"Invalid {resource_name} format: {value}. Must be lowercase alphanumeric with hyphens.")

    if validation_errors:
        raise EnvironmentError(f"Configuration validation errors: {'; '.join(validation_errors)}")


def _is_valid_location(location: str) -> bool:
    """Validate GCP location format (e.g., us-central1, europe-west1)."""
    import re
    # GCP location pattern: continent-region-zone or continent-region
    pattern = r'^[a-z]+-[a-z0-9]+-?[a-z0-9]*'
    return bool(re.match(pattern, location))


def _is_valid_resource_name(name: str) -> bool:
    """Validate GCP resource name format (lowercase alphanumeric with hyphens)."""
    import re
    # Must start with letter, can contain lowercase letters, numbers, and hyphens
    pattern = r'^[a-z][a-z0-9-]*[a-z0-9]'
    return bool(re.match(pattern, name)) and len(name) <= 63


def log_configuration_summary(config: Dict[str, str]) -> None:
    """
    Log a summary of the loaded configuration (excluding sensitive data).

    Args:
        config: Configuration dictionary
    """
    logger.info("=== Enterprise Dataplex Configuration Summary ===")
    logger.info(f"Environment: {config.get('ENVIRONMENT', 'unknown')}")
    logger.info(f"Project: {config.get('PROJECT_ID', 'unknown')}")
    logger.info(f"Location: {config.get('LOCATION', 'unknown')}")

    logger.info("--- Dataplex Resources ---")
    logger.info(f"Lake: {config.get('DATAPLEX_LAKE', 'unknown')}")
    logger.info(f"Zone: {config.get('DATAPLEX_ZONE', 'unknown')}")
    logger.info(f"Glossary: {config.get('GLOSSARY_ID', 'unknown')}")
    logger.info(f"Taxonomy: {config.get('TAXONOMY_ID', 'unknown')}")

    logger.info("--- Governance Settings ---")
    logger.info(f"Enhanced Features: {config.get('ENABLE_ENHANCED_GLOSSARY_FEATURES', 'unknown')}")
    logger.info(f"Column Security: {config.get('ENABLE_COLUMN_LEVEL_SECURITY', 'unknown')}")
    logger.info(f"Data Masking: {config.get('ENABLE_DATA_MASKING', 'unknown')}")
    logger.info(f"Encryption: {config.get('ENABLE_ENCRYPTION', 'unknown')}")
    logger.info(f"Audit Level: {config.get('AUDIT_LOG_LEVEL', 'unknown')}")
    logger.info("=== Configuration Summary Complete ===")


def get_service_specific_config(service_name: str, config: Dict[str, str]) -> Dict[str, Any]:
    """
    Get service-specific configuration for multi-service support.

    Args:
        service_name: Name of the service (bigquery, cloudsql, gcs, etc.)
        config: Base configuration dictionary

    Returns:
        dict: Service-specific configuration
    """
    base_service_config = {
        "project_id": config.get("PROJECT_ID"),
        "location": config.get("LOCATION"),
        "lake_name": config.get("DATAPLEX_LAKE"),
        "zone_name": config.get("DATAPLEX_ZONE")
    }

    if service_name.lower() == "bigquery":
        return {
            **base_service_config,
            "enable_column_security": config.get("ENABLE_COLUMN_LEVEL_SECURITY", "true").lower() in ("true", "1",
                                                                                                     "yes"),
            "enable_policy_tags": True,
            "default_dataset_location": config.get("LOCATION"),
            "audit_log_level": config.get("AUDIT_LOG_LEVEL", "INFO")
        }

    elif service_name.lower() == "cloudsql":
        return {
            **base_service_config,
            "enable_ssl": True,
            "connection_timeout": 30,
            "enable_audit_logs": config.get("AUDIT_LOG_LEVEL", "INFO") in ("DEBUG", "INFO"),
            "backup_retention_days": 7
        }

    elif service_name.lower() == "gcs":
        return {
            **base_service_config,
            "bucket_name": config.get("GCS_BUCKET_NAME"),
            "default_storage_class": "STANDARD",
            "enable_versioning": True,
            "lifecycle_rules_enabled": True
        }

    elif service_name.lower() == "spanner":
        return {
            **base_service_config,
            "instance_config": f"{config.get('LOCATION')}-config",
            "node_count": 1,
            "enable_audit_logs": True
        }

    elif service_name.lower() == "bigtable":
        return {
            **base_service_config,
            "instance_type": "PRODUCTION",
            "cluster_config": f"{config.get('LOCATION')}-c",
            "storage_type": "HDD"  # or SSD for production
        }

    elif service_name.lower() == "pubsub":
        return {
            **base_service_config,
            "message_retention_duration": "604800s",  # 7 days
            "enable_message_ordering": False,
            "ack_deadline_seconds": 10
        }

    else:
        logger.warning(f"Unknown service name: {service_name}, returning base config")
        return base_service_config


def get_governance_policy_config(config: Dict[str, str]) -> Dict[str, Any]:
    """
    Get governance and policy configuration for enterprise deployment.

    Args:
        config: Base configuration dictionary

    Returns:
        dict: Governance policy configuration
    """
    return {
        # Data classification policies
        "enable_auto_classification": True,
        "classification_confidence_threshold": 0.8,
        "phi_detection_enabled": True,
        "pii_detection_enabled": True,
        "gdpr_compliance_enabled": True,

        # Access control policies
        "enable_column_level_security": config.get("ENABLE_COLUMN_LEVEL_SECURITY", "true").lower() in ("true", "1",
                                                                                                       "yes"),
        "enable_row_level_security": True,
        "default_access_level": "restricted",

        # Data protection policies
        "enable_data_masking": config.get("ENABLE_DATA_MASKING", "true").lower() in ("true", "1", "yes"),
        "enable_encryption": config.get("ENABLE_ENCRYPTION", "true").lower() in ("true", "1", "yes"),
        "default_retention_period": config.get("DEFAULT_RETENTION_PERIOD", "7_years"),

        # Audit and monitoring
        "audit_log_level": config.get("AUDIT_LOG_LEVEL", "INFO"),
        "enable_drift_detection": True,
        "compliance_scan_frequency": "daily",

        # Policy enforcement
        "enforce_glossary_terms": True,
        "enforce_policy_tags": True,
        "auto_apply_aspects": True,

        # Taxonomy configuration
        "taxonomy_id": config.get("TAXONOMY_ID"),
        "taxonomy_full_name": config.get("TAXONOMY_FULL_NAME"),
        "policy_tag_hierarchy": {
            "sensitive": {
                "phi": ["medical_records", "patient_data", "health_info"],
                "pii": ["personal_identifiers", "contact_info", "financial_data"],
                "confidential": ["business_secrets", "internal_data"]
            },
            "public": {
                "general": ["reference_data", "public_datasets"]
            }
        }
    }


def validate_enterprise_deployment() -> Dict[str, Any]:
    """
    Perform comprehensive validation for enterprise deployment readiness.
    Returns:
        dict: Validation results with recommendations
    """
    try:
        config = load_and_validate_config()

        validation_results = {
            "status": "success",
            "environment": config.get("ENVIRONMENT"),
            "validations": [],
            "warnings": [],
            "recommendations": []
        }

        # Core infrastructure validation
        core_validations = [
            {"check": "project_id_set", "passed": bool(config.get("PROJECT_ID"))},
            {"check": "location_valid", "passed": _is_valid_location(config.get("LOCATION", ""))},
            {"check": "dataplex_lake_configured", "passed": bool(config.get("DATAPLEX_LAKE"))},
            {"check": "glossary_configured", "passed": bool(config.get("GLOSSARY_ID"))},
            {"check": "taxonomy_configured", "passed": bool(config.get("TAXONOMY_ID"))}
        ]

        validation_results["validations"].extend(core_validations)

        # Security validation
        security_checks = [
            {"check": "column_security_enabled",
             "passed": config.get("ENABLE_COLUMN_LEVEL_SECURITY", "").lower() == "true"},
            {"check": "encryption_enabled", "passed": config.get("ENABLE_ENCRYPTION", "").lower() == "true"},
            {"check": "audit_logging_configured", "passed": bool(config.get("AUDIT_LOG_LEVEL"))}
        ]

        validation_results["validations"].extend(security_checks)

        # Generate recommendations based on environment
        environment = config.get("ENVIRONMENT", "").lower()

        if environment == "production":
            if config.get("ENABLE_DELETE_GLOSSARY", "").lower() == "true":
                validation_results["warnings"].append("Glossary deletion is enabled in production environment")

            if config.get("AUDIT_LOG_LEVEL", "") == "DEBUG":
                validation_results["warnings"].append("Debug logging enabled in production - consider INFO or WARN")

            validation_results["recommendations"].extend([
                "Enable all security features in production",
                "Set up monitoring and alerting for governance operations",
                "Configure backup and disaster recovery procedures"
            ])

        # Check if all validations passed
        failed_validations = [v for v in validation_results["validations"] if not v["passed"]]
        if failed_validations:
            validation_results["status"] = "failed"
            validation_results["failed_checks"] = [v["check"] for v in failed_validations]

        return validation_results

    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "validations": [],
            "warnings": [],
            "recommendations": ["Fix configuration errors before deployment"]
        }


def get_deployment_manifest() -> Dict[str, Any]:
    """
    Generate a deployment manifest for the enterprise governance platform.
    Returns:
        dict: Complete deployment configuration manifest
    """
    try:
        config = load_and_validate_config()

        manifest = {
            "deployment_info": {
                "environment": config.get("ENVIRONMENT"),
                "project_id": config.get("PROJECT_ID"),
                "location": config.get("LOCATION"),
                "version": config.get("VERSION", "1.0.0"),
                "deployment_timestamp": config.get("DEPLOYMENT_TIMESTAMP", "")
            },

            "dataplex_resources": {
                "lake": {
                    "name": config.get("DATAPLEX_LAKE"),
                    "full_name": config.get("DATAPLEX_LAKE_FULL_NAME")
                },
                "zone": {
                    "name": config.get("DATAPLEX_ZONE"),
                    "full_name": config.get("DATAPLEX_ZONE_FULL_NAME")
                },
                "glossary": {
                    "id": config.get("GLOSSARY_ID"),
                    "full_name": config.get("GLOSSARY_FULL_NAME")
                }
            },

            "governance_config": get_governance_policy_config(config),

            "service_configs": {
                service: get_service_specific_config(service, config)
                for service in ["bigquery", "cloudsql", "gcs", "spanner", "bigtable", "pubsub"]
            },

            "security_settings": {
                "column_level_security": config.get("ENABLE_COLUMN_LEVEL_SECURITY", "").lower() == "true",
                "data_masking": config.get("ENABLE_DATA_MASKING", "").lower() == "true",
                "encryption": config.get("ENABLE_ENCRYPTION", "").lower() == "true",
                "audit_level": config.get("AUDIT_LOG_LEVEL", "INFO")
            }
        }

        return manifest

    except Exception as e:
        logger.error(f"Failed to generate deployment manifest: {e}")
        raise


# Export configuration loading function for backward compatibility
def load_config():
    """Backward compatibility wrapper for load_and_validate_config()."""
    return load_and_validate_config()


if __name__ == "__main__":
    # Test enterprise configuration system
    try:
        logger.info("Testing enterprise configuration system...")

        # Load and validate configuration
        config = load_and_validate_config()

        # Run deployment validation
        validation = validate_enterprise_deployment()
        print(f"Deployment validation: {validation['status']}")

        if validation["warnings"]:
            print("Warnings:", validation["warnings"])

        if validation["recommendations"]:
            print("Recommendations:", validation["recommendations"])

        # Generate deployment manifest
        manifest = get_deployment_manifest()
        print(f"Deployment manifest generated for environment: {manifest['deployment_info']['environment']}")

        logger.info("✓ Enterprise configuration system test completed successfully")

    except Exception as e:
        logger.error(f"Configuration system test failed: {e}")
        raise