# glossaryservice/service/handlers/glossary_handler.py
"""
GlossaryHandler - Core Glossary CRUD Operations

Handles the top-level glossary management operations including:
- Glossary creation, retrieval, updates, and deletion
- Validation and health checks
- Integration with caching for performance
- Audit logging for all operations
"""

import time
from typing import Dict, List, Any, Optional
from datetime import datetime
from googleapiclient.errors import HttpError

# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger
from common.utils.operation_utils import wait_for_operation

# Import our new helper modules
from glossaryservice.service.helpers.dataplex_client_helper import DataplexClientHelper
from glossaryservice.service.utils.cache_manager import CacheManager, CacheType


class GlossaryHandler:
    """
    Handler for core glossary CRUD operations.
    Manages the top-level business glossary entity.
    """

    def __init__(self, client_helper: DataplexClientHelper, cache_manager: CacheManager, logger_inst,
                 audit_logger: AuditLogger):
        """Initialize with client helper, cache manager, and shared logging."""
        self.client_helper = client_helper
        self.cache_manager = cache_manager
        self.logger = logger_inst or setup_logger("glossary_handler")
        self.audit_logger = audit_logger

        # Configuration from client helper
        self.config = client_helper.config

        self.logger.debug("GlossaryHandler initialized")

    # -------------------------------------------------------------------------
    # Core Glossary CRUD Operations
    # -------------------------------------------------------------------------

    def create_glossary(self, display_name: str = None, description: str = None, labels: Dict[str, str] = None) -> Dict[
        str, Any]:
        """
        Create the main business glossary if it doesn't exist.

        Args:
            display_name: Human-readable name for the glossary
            description: Description of the glossary purpose
            labels: Optional labels for classification
        """
        try:
            # Build default values
            glossary_id = self.client_helper.build_resource_names()["glossary_id"]
            display_name = display_name or f"Business Glossary - {glossary_id}"
            description = description or "Central business vocabulary and term definitions for data governance"
            labels = labels or {}

            self.audit_logger.info("GLOSSARY_CREATE_START", "Creating business glossary", {
                "glossary_id": glossary_id,
                "display_name": display_name
            })

            # Check if glossary already exists (with caching)
            existing_glossary = self.get_glossary()
            if existing_glossary:
                self.logger.info(f"Glossary already exists: {glossary_id}")
                self.audit_logger.info("GLOSSARY_CREATE_SKIPPED", "Glossary already exists", {
                    "glossary_id": glossary_id,
                    "existing_name": existing_glossary.get("name")
                })
                return existing_glossary

            # Create glossary
            glossary_body = {
                "displayName": display_name,
                "description": description
            }

            # Add labels if provided
            if labels:
                glossary_body["labels"] = labels

            # Get required clients and resource names
            dataplex_service = self.client_helper.get_dataplex_service()
            parent_location = self.client_helper.get_parent_location()

            self.logger.info(f"Creating glossary in location: {parent_location}")

            # Execute creation
            operation = dataplex_service.projects().locations().glossaries().create(
                parent=parent_location,
                glossaryId=glossary_id,
                body=glossary_body
            ).execute()

            # Handle operation result
            result = self._handle_glossary_operation(operation, "create")

            # Cache the result
            if result:
                self.cache_manager.set_glossary(result)

            self.audit_logger.info("GLOSSARY_CREATE_SUCCESS", "Business glossary created successfully", {
                "glossary_id": glossary_id,
                "resource_name": result.get("name") if result else None,
                "operation_id": operation.get("name")
            })

            return result

        except HttpError as he:
            if he.resp.status == 409:  # Already exists
                self.logger.info("Glossary already exists (409 conflict), retrieving existing...")
                existing = self.get_glossary()
                if existing:
                    return existing
                else:
                    raise ValueError("Glossary reported as existing but could not be retrieved")
            else:
                self.audit_logger.error("GLOSSARY_CREATE_HTTP_ERROR", "HTTP error creating glossary", {
                    "status_code": he.resp.status,
                    "error": str(he)
                })
                raise
        except Exception as e:
            self.audit_logger.error("GLOSSARY_CREATE_ERROR", "Unexpected error creating glossary", {
                "error": str(e)
            })
            raise

    def get_glossary(self, use_cache: bool = True) -> Optional[Dict[str, Any]]:
        """
        Get the business glossary details.

        Args:
            use_cache: Whether to use cached data if available
        """
        try:
            # Try cache first if enabled
            if use_cache:
                cached_glossary = self.cache_manager.get_glossary()
                if cached_glossary:
                    self.logger.debug("Retrieved glossary from cache")
                    return cached_glossary

            # Get from API
            glossary_name = self.client_helper.get_glossary_name()
            dataplex_service = self.client_helper.get_dataplex_service()

            self.logger.debug(f"Retrieving glossary from API: {glossary_name}")

            response = dataplex_service.projects().locations().glossaries().get(
                name=glossary_name
            ).execute()

            # Cache the result
            if response and use_cache:
                self.cache_manager.set_glossary(response)

            self.logger.debug(f"Retrieved glossary: {glossary_name}")
            return response

        except HttpError as he:
            if he.resp.status == 404:
                self.logger.debug(f"Glossary not found: {self.client_helper.get_glossary_name()}")
                return None
            else:
                self.logger.error(f"HTTP error retrieving glossary: {he}")
                raise
        except Exception as e:
            self.logger.error(f"Unexpected error retrieving glossary: {e}")
            raise

    def update_glossary(self, display_name: str = None, description: str = None, labels: Dict[str, str] = None) -> Dict[
        str, Any]:
        """
        Update glossary properties.

        Args:
            display_name: New display name
            description: New description
            labels: New labels (will replace existing)
        """
        try:
            # Get existing glossary
            existing_glossary = self.get_glossary(use_cache=False)  # Don't use cache for updates
            if not existing_glossary:
                raise ValueError("Glossary not found - cannot update")

            self.audit_logger.info("GLOSSARY_UPDATE_START", "Updating business glossary", {
                "glossary_name": existing_glossary.get("name"),
                "updates": {
                    "display_name": display_name is not None,
                    "description": description is not None,
                    "labels": labels is not None
                }
            })

            # Build update body
            update_body = existing_glossary.copy()

            if display_name is not None:
                update_body["displayName"] = display_name

            if description is not None:
                update_body["description"] = description

            if labels is not None:
                update_body["labels"] = labels

            # Execute update
            dataplex_service = self.client_helper.get_dataplex_service()

            response = dataplex_service.projects().locations().glossaries().patch(
                name=existing_glossary["name"],
                body=update_body
            ).execute()

            # Invalidate cache
            self.cache_manager.delete("main_glossary", CacheType.GLOSSARY)

            # Cache updated result
            if response:
                self.cache_manager.set_glossary(response)

            self.audit_logger.info("GLOSSARY_UPDATE_SUCCESS", "Glossary updated successfully", {
                "glossary_name": existing_glossary.get("name")
            })

            return response

        except Exception as e:
            self.audit_logger.error("GLOSSARY_UPDATE_ERROR", "Failed to update glossary", {
                "error": str(e)
            })
            raise

    def delete_glossary(self, force: bool = False, confirm_deletion: str = None) -> Dict[str, Any]:
        """
        Delete the business glossary (dangerous operation).

        Args:
            force: Must be True to proceed with deletion
            confirm_deletion: Must match glossary ID to confirm
        """
        try:
            if not force:
                raise ValueError("Glossary deletion requires force=True parameter")

            # Get glossary info for confirmation
            existing_glossary = self.get_glossary(use_cache=False)
            if not existing_glossary:
                self.logger.warning("Glossary not found - nothing to delete")
                return {"status": "not_found", "message": "Glossary does not exist"}

            glossary_id = self.client_helper.build_resource_names()["glossary_id"]

            # Require explicit confirmation for safety
            if confirm_deletion != glossary_id:
                raise ValueError(f"Deletion confirmation required: provide confirm_deletion='{glossary_id}'")

            self.audit_logger.warning("GLOSSARY_DELETE_START", "Starting glossary deletion (DANGEROUS)", {
                "glossary_name": existing_glossary.get("name"),
                "glossary_id": glossary_id,
                "force": force,
                "confirmed": True
            })

            # Check for dependencies (categories, terms)
            dependencies = self._check_glossary_dependencies()
            if dependencies["has_dependencies"] and not force:
                raise ValueError(f"Glossary has dependencies that must be deleted first: {dependencies}")

            # Execute deletion
            dataplex_service = self.client_helper.get_dataplex_service()
            glossary_name = existing_glossary["name"]

            operation = dataplex_service.projects().locations().glossaries().delete(
                name=glossary_name
            ).execute()

            # Handle operation result
            result = self._handle_glossary_operation(operation, "delete")

            # Clear all related caches
            self._clear_all_caches()

            self.audit_logger.warning("GLOSSARY_DELETE_SUCCESS", "Glossary deleted successfully", {
                "glossary_name": glossary_name,
                "glossary_id": glossary_id
            })

            return result or {"status": "deleted", "glossary_name": glossary_name}

        except Exception as e:
            self.audit_logger.error("GLOSSARY_DELETE_ERROR", "Failed to delete glossary", {
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Glossary Status and Validation
    # -------------------------------------------------------------------------

    def glossary_exists(self, use_cache: bool = True) -> bool:
        """Check if the business glossary exists."""
        try:
            result = self.get_glossary(use_cache=use_cache)
            return result is not None
        except Exception as e:
            self.logger.error(f"Error checking glossary existence: {e}")
            return False

    def validate_glossary(self) -> Dict[str, Any]:
        """Validate glossary state and configuration."""
        try:
            validation_result = {
                "status": "valid",
                "checks": {},
                "warnings": [],
                "errors": []
            }

            # Check if glossary exists
            glossary = self.get_glossary(use_cache=False)
            if not glossary:
                validation_result["status"] = "invalid"
                validation_result["errors"].append("Glossary does not exist")
                return validation_result

            validation_result["checks"]["glossary_exists"] = True

            # Check required fields
            required_fields = ["name", "displayName"]
            for field in required_fields:
                if not glossary.get(field):
                    validation_result["errors"].append(f"Missing required field: {field}")
                    validation_result["status"] = "invalid"
                else:
                    validation_result["checks"][f"has_{field}"] = True

            # Check optional but recommended fields
            recommended_fields = ["description"]
            for field in recommended_fields:
                if not glossary.get(field):
                    validation_result["warnings"].append(f"Missing recommended field: {field}")
                else:
                    validation_result["checks"][f"has_{field}"] = True

            # Check resource name format
            expected_name = self.client_helper.get_glossary_name()
            actual_name = glossary.get("name")
            if actual_name != expected_name:
                validation_result["warnings"].append(
                    f"Resource name mismatch: expected {expected_name}, got {actual_name}")
            else:
                validation_result["checks"]["resource_name_correct"] = True

            # Check dependencies (get basic stats)
            try:
                dependencies = self._check_glossary_dependencies()
                validation_result["checks"]["dependencies_checked"] = True
                validation_result["stats"] = dependencies
            except Exception as e:
                validation_result["warnings"].append(f"Could not check dependencies: {e}")

            return validation_result

        except Exception as e:
            return {
                "status": "error",
                "error": str(e),
                "checks": {},
                "warnings": [],
                "errors": [str(e)]
            }

    def ensure_glossary_exists(self, auto_create: bool = True) -> Dict[str, Any]:
        """
        Ensure the main glossary exists, optionally creating it.

        Args:
            auto_create: If True, create glossary if it doesn't exist
        """
        try:
            glossary = self.get_glossary(use_cache=False)

            if glossary:
                self.logger.debug("Glossary exists and is accessible")
                return glossary

            if not auto_create:
                raise ValueError("Glossary does not exist and auto_create=False")

            self.logger.info("Glossary does not exist, creating...")
            return self.create_glossary()

        except Exception as e:
            self.logger.error(f"Failed to ensure glossary exists: {e}")
            raise

    # -------------------------------------------------------------------------
    # Glossary Statistics and Information
    # -------------------------------------------------------------------------

    def get_glossary_stats(self) -> Dict[str, Any]:
        """Get comprehensive statistics about the glossary."""
        try:
            glossary = self.get_glossary()
            if not glossary:
                return {"error": "Glossary not found"}

            # Basic glossary info
            stats = {
                "glossary_info": {
                    "name": glossary.get("name"),
                    "display_name": glossary.get("displayName"),
                    "description": glossary.get("description"),
                    "labels": glossary.get("labels", {}),
                    "created_time": glossary.get("createTime"),
                    "updated_time": glossary.get("updateTime")
                },
                "resource_counts": {
                    "categories": 0,  # Will be filled by other handlers
                    "terms": 0,  # Will be filled by other handlers
                    "relationships": 0  # Will be filled by other handlers
                },
                "cache_info": {
                    "glossary_cached": self.cache_manager.exists("main_glossary", CacheType.GLOSSARY),
                    "categories_cached": len(
                        [k for k in self.cache_manager._cache.keys() if k.startswith("categories:")]),
                    "terms_cached": len([k for k in self.cache_manager._cache.keys() if k.startswith("terms:")])
                }
            }

            return stats

        except Exception as e:
            self.logger.error(f"Error getting glossary stats: {e}")
            return {"error": str(e)}

    def get_glossary_health(self) -> Dict[str, Any]:
        """Get health status of the glossary."""
        try:
            health_result = {
                "service": "GlossaryHandler",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "overall_status": "healthy",
                "components": {}
            }

            # Check glossary existence and accessibility
            try:
                glossary = self.get_glossary(use_cache=False)
                if glossary:
                    health_result["components"]["glossary_access"] = {
                        "status": "healthy",
                        "message": "Glossary is accessible"
                    }
                else:
                    health_result["components"]["glossary_access"] = {
                        "status": "unhealthy",
                        "message": "Glossary not found"
                    }
                    health_result["overall_status"] = "unhealthy"
            except Exception as e:
                health_result["components"]["glossary_access"] = {
                    "status": "unhealthy",
                    "error": str(e)
                }
                health_result["overall_status"] = "unhealthy"

            # Check client helper health
            try:
                client_health = self.client_helper.comprehensive_health_check()
                health_result["components"]["client_helper"] = client_health

                if client_health["overall_status"] != "healthy":
                    health_result["overall_status"] = "degraded"

            except Exception as e:
                health_result["components"]["client_helper"] = {
                    "status": "unhealthy",
                    "error": str(e)
                }
                health_result["overall_status"] = "unhealthy"

            # Check cache manager health
            try:
                cache_health = self.cache_manager.get_cache_health()
                health_result["components"]["cache_manager"] = cache_health

                if cache_health["status"] != "healthy":
                    health_result["overall_status"] = "degraded"

            except Exception as e:
                health_result["components"]["cache_manager"] = {
                    "status": "unhealthy",
                    "error": str(e)
                }
                # Cache issues don't make overall status unhealthy

            return health_result

        except Exception as e:
            return {
                "service": "GlossaryHandler",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "overall_status": "error",
                "error": str(e)
            }

    # -------------------------------------------------------------------------
    # Private Helper Methods
    # -------------------------------------------------------------------------

    def _handle_glossary_operation(self, operation: Dict[str, Any], operation_type: str) -> Optional[Dict[str, Any]]:
        """Handle the result of a glossary operation (create/delete)."""
        try:
            if "name" in operation:
                # Long-running operation - wait for completion
                self.logger.info(f"Waiting for {operation_type} operation to complete...")

                dataplex_service = self.client_helper.get_dataplex_service()
                result = wait_for_operation(dataplex_service, operation["name"], max_wait=120)

                self.logger.info(f"Glossary {operation_type} operation completed")
                return result
            else:
                # Synchronous operation
                self.logger.info(f"Glossary {operation_type} completed synchronously")
                return operation

        except Exception as e:
            self.logger.error(f"Error handling {operation_type} operation: {e}")
            raise

    def _check_glossary_dependencies(self) -> Dict[str, Any]:
        """Check for dependent resources (categories, terms)."""
        try:
            # This is a placeholder - would integrate with other handlers
            # For now, return basic structure
            return {
                "has_dependencies": False,  # Placeholder
                "categories": 0,  # Would be filled by CategoryHandler
                "terms": 0,  # Would be filled by TermHandler
                "details": {
                    "categories": [],
                    "terms": []
                }
            }

        except Exception as e:
            self.logger.error(f"Error checking glossary dependencies: {e}")
            return {"has_dependencies": True, "error": str(e)}

    def _clear_all_caches(self):
        """Clear all caches related to the glossary."""
        try:
            # Clear all cache types
            for cache_type in CacheType:
                cleared = self.cache_manager.clear(cache_type)
                self.logger.debug(f"Cleared {cache_type.value} cache: {cleared} entries")

            self.logger.info("All glossary-related caches cleared")

        except Exception as e:
            self.logger.warning(f"Error clearing caches: {e}")

    # -------------------------------------------------------------------------
    # Integration Points (for other handlers)
    # -------------------------------------------------------------------------

    def get_glossary_for_operations(self) -> str:
        """Get glossary resource name for operations by other handlers."""
        glossary = self.ensure_glossary_exists()
        return glossary.get("name")

    def invalidate_glossary_cache(self):
        """Invalidate glossary cache (called by other handlers on changes)."""
        self.cache_manager.delete("main_glossary", CacheType.GLOSSARY)
        self.logger.debug("Glossary cache invalidated")

    def get_handler_status(self) -> Dict[str, Any]:
        """Get status of the GlossaryHandler."""
        return {
            "handler": "GlossaryHandler",
            "glossary_exists": self.glossary_exists(),
            "cache_enabled": True,
            "glossary_cached": self.cache_manager.exists("main_glossary", CacheType.GLOSSARY)
        }