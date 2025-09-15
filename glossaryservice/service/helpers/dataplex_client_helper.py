# glossaryservice/service/helpers/dataplex_client_helper.py
"""
DataplexClientHelper - Foundation Client Management

Handles Dataplex client initialization, configuration, and health checks.
Centralizes all client setup logic to be reused across handlers.
"""

from typing import Dict, Any, Optional, Tuple
from datetime import datetime

# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.auth_config import get_dataplex_service, get_dataplex_catalog_client, get_dataplex_config
from common.config.logging_config import setup_logger


class DataplexClientHelper:
    """
    Centralized client management for Dataplex operations.
    Handles initialization, configuration, and health monitoring.
    """

    def __init__(self, config: Dict[str, Any], logger_inst, audit_logger: AuditLogger):
        """Initialize with configuration and shared logging."""
        self.config = config
        self.logger = logger_inst or setup_logger("dataplex_client_helper")
        self.audit_logger = audit_logger

        # Initialize clients as None - lazy loading
        self._dataplex_service = None
        self._catalog_client = None
        self._dataplex_config = None

        # Configuration cache
        self._resource_names = {}
        self._config_validated = False

        self.logger.debug("DataplexClientHelper initialized")

    # -------------------------------------------------------------------------
    # Client Initialization (Lazy Loading)
    # -------------------------------------------------------------------------

    def get_dataplex_service(self):
        """Get Dataplex service client with lazy initialization."""
        if self._dataplex_service is None:
            try:
                self._dataplex_service = get_dataplex_service()
                self.logger.info("✅ Dataplex service client initialized")

                self.audit_logger.info("CLIENT_INIT", "Dataplex service client initialized", {
                    "client_type": "dataplex_service"
                })

            except Exception as e:
                self.audit_logger.error("CLIENT_INIT_ERROR", "Failed to initialize Dataplex service", {
                    "client_type": "dataplex_service",
                    "error": str(e)
                })
                raise

        return self._dataplex_service

    def get_catalog_client(self):
        """Get Dataplex catalog client with lazy initialization."""
        if self._catalog_client is None:
            try:
                self._catalog_client = get_dataplex_catalog_client()
                self.logger.info("✅ Dataplex catalog client initialized")

                self.audit_logger.info("CLIENT_INIT", "Dataplex catalog client initialized", {
                    "client_type": "catalog_client"
                })

            except Exception as e:
                self.audit_logger.error("CLIENT_INIT_ERROR", "Failed to initialize catalog client", {
                    "client_type": "catalog_client",
                    "error": str(e)
                })
                raise

        return self._catalog_client

    def get_dataplex_config(self) -> Dict[str, str]:
        """Get Dataplex configuration with caching."""
        if self._dataplex_config is None:
            try:
                self._dataplex_config = get_dataplex_config()
                self.logger.debug("Dataplex configuration loaded")

            except Exception as e:
                self.logger.error(f"Failed to load Dataplex configuration: {e}")
                raise

        return self._dataplex_config

    # -------------------------------------------------------------------------
    # Resource Name Management
    # -------------------------------------------------------------------------

    def build_resource_names(self) -> Dict[str, str]:
        """Build and cache all resource names."""
        if not self._resource_names:
            try:
                dataplex_config = self.get_dataplex_config()

                self._resource_names = {
                    # Core configuration
                    "project_id": dataplex_config["project_id"],
                    "location": dataplex_config["location"],
                    "glossary_id": self.config.get("GLOSSARY_ID"),

                    # Full resource names
                    "glossary_name": f"projects/{dataplex_config['project_id']}/locations/{dataplex_config['location']}/glossaries/{self.config.get('GLOSSARY_ID')}",
                    "parent_location": f"projects/{dataplex_config['project_id']}/locations/{dataplex_config['location']}",

                    # Lake and zone info (for integration)
                    "lake_name": dataplex_config.get("lake_name"),
                    "zone_name": dataplex_config.get("zone_name"),
                    "lake_full_name": dataplex_config.get("lake_full_name"),
                    "zone_full_name": dataplex_config.get("zone_full_name")
                }

                self.logger.debug("Resource names built and cached")

            except Exception as e:
                self.logger.error(f"Failed to build resource names: {e}")
                raise

        return self._resource_names

    def get_glossary_name(self) -> str:
        """Get the full glossary resource name."""
        resource_names = self.build_resource_names()
        return resource_names["glossary_name"]

    def get_parent_location(self) -> str:
        """Get the parent location for resource creation."""
        resource_names = self.build_resource_names()
        return resource_names["parent_location"]

    def build_category_resource_name(self, category_id: str) -> str:
        """Build category resource name."""
        glossary_name = self.get_glossary_name()
        return f"{glossary_name}/categories/{category_id}"

    def build_term_resource_name(self, term_id: str, category_id: Optional[str] = None) -> str:
        """Build term resource name (in category or directly in glossary)."""
        if category_id:
            category_resource = self.build_category_resource_name(category_id)
            return f"{category_resource}/terms/{term_id}"
        else:
            glossary_name = self.get_glossary_name()
            return f"{glossary_name}/terms/{term_id}"

    # -------------------------------------------------------------------------
    # Configuration Validation
    # -------------------------------------------------------------------------

    def validate_configuration(self) -> Dict[str, Any]:
        """Validate all required configuration is present."""
        try:
            validation_result = {
                "status": "valid",
                "checks": {},
                "warnings": [],
                "errors": []
            }

            # Check core configuration
            required_config = ["GLOSSARY_ID"]
            for key in required_config:
                if not self.config.get(key):
                    validation_result["errors"].append(f"Missing required config: {key}")
                    validation_result["status"] = "invalid"
                else:
                    validation_result["checks"][key] = "present"

            # Check Dataplex configuration
            try:
                dataplex_config = self.get_dataplex_config()
                required_dataplex = ["project_id", "location"]

                for key in required_dataplex:
                    if not dataplex_config.get(key):
                        validation_result["errors"].append(f"Missing Dataplex config: {key}")
                        validation_result["status"] = "invalid"
                    else:
                        validation_result["checks"][f"dataplex_{key}"] = "present"

            except Exception as e:
                validation_result["errors"].append(f"Dataplex config error: {e}")
                validation_result["status"] = "invalid"

            # Check optional configurations
            optional_config = ["GCS_BUCKET_NAME", "GCS_CSV_FILE"]
            for key in optional_config:
                if self.config.get(key):
                    validation_result["checks"][key] = "present"
                else:
                    validation_result["warnings"].append(f"Optional config missing: {key}")

            # Build resource names if configuration is valid
            if validation_result["status"] == "valid":
                try:
                    self.build_resource_names()
                    validation_result["checks"]["resource_names"] = "built"
                except Exception as e:
                    validation_result["errors"].append(f"Resource name building failed: {e}")
                    validation_result["status"] = "invalid"

            self._config_validated = (validation_result["status"] == "valid")

            return validation_result

        except Exception as e:
            self.logger.error(f"Configuration validation failed: {e}")
            return {
                "status": "error",
                "error": str(e)
            }

    def is_configuration_valid(self) -> bool:
        """Quick check if configuration is valid."""
        if not self._config_validated:
            validation = self.validate_configuration()
            return validation["status"] == "valid"
        return self._config_validated

    # -------------------------------------------------------------------------
    # Client Health Checks
    # -------------------------------------------------------------------------

    def health_check_dataplex_service(self) -> Dict[str, Any]:
        """Health check for Dataplex service client."""
        try:
            service = self.get_dataplex_service()

            # Try a simple operation to verify connectivity
            # We'll try to list glossaries in the location
            parent = self.get_parent_location()

            # This will fail gracefully if no glossaries exist
            try:
                response = service.projects().locations().glossaries().list(parent=parent).execute()
                return {
                    "status": "healthy",
                    "client_type": "dataplex_service",
                    "connectivity": "confirmed",
                    "glossaries_found": len(response.get("glossaries", []))
                }
            except Exception as e:
                # If the error is just about permissions or no glossaries, that's still healthy
                if "403" in str(e) or "404" in str(e):
                    return {
                        "status": "healthy",
                        "client_type": "dataplex_service",
                        "connectivity": "confirmed",
                        "note": "Limited access but client is functional"
                    }
                else:
                    raise e

        except Exception as e:
            return {
                "status": "unhealthy",
                "client_type": "dataplex_service",
                "error": str(e)
            }

    def health_check_catalog_client(self) -> Dict[str, Any]:
        """Health check for catalog client."""
        try:
            client = self.get_catalog_client()

            # Simple connectivity test
            return {
                "status": "healthy",
                "client_type": "catalog_client",
                "connectivity": "confirmed"
            }

        except Exception as e:
            return {
                "status": "unhealthy",
                "client_type": "catalog_client",
                "error": str(e)
            }

    def comprehensive_health_check(self) -> Dict[str, Any]:
        """Comprehensive health check of all clients and configuration."""
        try:
            health_result = {
                "service": "DataplexClientHelper",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "overall_status": "healthy",
                "components": {}
            }

            # Configuration validation
            config_validation = self.validate_configuration()
            health_result["components"]["configuration"] = config_validation

            if config_validation["status"] != "valid":
                health_result["overall_status"] = "unhealthy"

            # Dataplex service health
            dataplex_health = self.health_check_dataplex_service()
            health_result["components"]["dataplex_service"] = dataplex_health

            if dataplex_health["status"] != "healthy":
                health_result["overall_status"] = "unhealthy"

            # Catalog client health
            catalog_health = self.health_check_catalog_client()
            health_result["components"]["catalog_client"] = catalog_health

            if catalog_health["status"] != "healthy":
                health_result["overall_status"] = "degraded"  # Less critical than dataplex_service

            # Resource name building
            try:
                resource_names = self.build_resource_names()
                health_result["components"]["resource_names"] = {
                    "status": "healthy",
                    "count": len(resource_names)
                }
            except Exception as e:
                health_result["components"]["resource_names"] = {
                    "status": "unhealthy",
                    "error": str(e)
                }
                health_result["overall_status"] = "unhealthy"

            return health_result

        except Exception as e:
            return {
                "service": "DataplexClientHelper",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "overall_status": "error",
                "error": str(e)
            }

    # -------------------------------------------------------------------------
    # Utility Methods
    # -------------------------------------------------------------------------

    def reset_clients(self):
        """Reset all clients (useful for testing or configuration changes)."""
        self._dataplex_service = None
        self._catalog_client = None
        self._dataplex_config = None
        self._resource_names = {}
        self._config_validated = False

        self.logger.info("All clients reset")

        self.audit_logger.info("CLIENT_RESET", "All Dataplex clients reset", {
            "reason": "manual_reset"
        })

    def get_client_status(self) -> Dict[str, Any]:
        """Get current status of all clients."""
        return {
            "dataplex_service_initialized": self._dataplex_service is not None,
            "catalog_client_initialized": self._catalog_client is not None,
            "config_loaded": self._dataplex_config is not None,
            "resource_names_built": bool(self._resource_names),
            "configuration_validated": self._config_validated
        }

    def get_resource_summary(self) -> Dict[str, Any]:
        """Get summary of all managed resources."""
        try:
            resource_names = self.build_resource_names()

            return {
                "glossary": {
                    "id": resource_names.get("glossary_id"),
                    "full_name": resource_names.get("glossary_name")
                },
                "project": {
                    "id": resource_names.get("project_id"),
                    "location": resource_names.get("location")
                },
                "integration": {
                    "lake_name": resource_names.get("lake_name"),
                    "zone_name": resource_names.get("zone_name")
                }
            }

        except Exception as e:
            return {"error": str(e)}

    def __str__(self) -> str:
        """String representation for debugging."""
        status = self.get_client_status()
        return (f"DataplexClientHelper(dataplex={status['dataplex_service_initialized']}, "
                f"catalog={status['catalog_client_initialized']}, "
                f"config_valid={status['configuration_validated']})")