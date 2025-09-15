# glossaryservice/service/managers/delete_manager.py
"""
DeleteManager - Business Logic Layer for Glossary Delete Operations.
Handles dangerous delete operations with safety checks and dependency validation.
Delegates to DataplexGlossaryService while adding business logic and safety measures.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime

from auditloggingservice.audit_logger import AuditLogger


class DeleteManager:
    """
    Business logic manager for glossary delete operations.
    Adds safety checks, dependency validation, and batch operations.
    """

    def __init__(self, config: Dict[str, Any], logger, audit_logger: AuditLogger, dataplex_service):
        """
        Initialize DeleteManager with dependencies.

        Args:
            config: Configuration dictionary
            logger: Logger instance
            audit_logger: Audit logger instance
            dataplex_service: DataplexGlossaryService instance
        """
        self.config = config
        self.logger = logger
        self.audit_logger = audit_logger
        self.dataplex_service = dataplex_service

        # Delete operation configuration
        self.delete_enabled = config.get("ENABLE_DELETE_GLOSSARY", "false").lower() == "true"
        self.require_confirmation = config.get("REQUIRE_DELETE_CONFIRMATION", "true").lower() == "true"
        self.max_batch_size = int(config.get("MAX_DELETE_BATCH_SIZE", 50))
        self.check_references_default = config.get("CHECK_REFERENCES_BY_DEFAULT", "true").lower() == "true"

        self.logger.info("✅ DeleteManager initialized successfully")
        self.audit_logger.info("DELETE_MANAGER_INIT", "Delete Manager initialized", {
            "delete_enabled": self.delete_enabled,
            "require_confirmation": self.require_confirmation,
            "max_batch_size": self.max_batch_size
        })

    # -------------------------------------------------------------------------
    # Main Delete Orchestration Method (Called by Orchestrator)
    # -------------------------------------------------------------------------

    def delete_glossary_item(
            self,
            auth_context: Dict[str, Any],
            delete_type: str,
            item_id: str,
            force_delete: bool = False
    ) -> Dict[str, Any]:
        """
        Main delete orchestration method called by orchestrator.
        Routes to specific delete methods based on type.
        """
        try:
            # Security validation
            self._validate_delete_permissions(auth_context, delete_type, item_id)

            self.audit_logger.warning("DELETE_OPERATION_START", f"Starting {delete_type} deletion", {
                "type": delete_type,
                "id": item_id,
                "force": force_delete,
                "principal": auth_context.get("principal")
            })

            # Route to specific delete method
            if delete_type == "term":
                result = self._delete_term_with_safety(item_id, force_delete)
            elif delete_type == "category":
                result = self._delete_category_with_safety(item_id, force_delete)
            elif delete_type == "glossary":
                result = self._delete_glossary_with_safety(item_id, force_delete)
            else:
                raise ValueError(f"Invalid delete type: {delete_type}")

            # Add metadata to result
            result.update({
                "delete_type": delete_type,
                "item_id": item_id,
                "force_delete": force_delete,
                "principal": auth_context.get("principal"),
                "timestamp": datetime.utcnow().isoformat() + "Z"
            })

            self.audit_logger.warning("DELETE_OPERATION_SUCCESS", f"{delete_type} deleted successfully", {
                "id": item_id,
                "principal": auth_context.get("principal")
            })

            return result

        except Exception as e:
            self.audit_logger.error("DELETE_OPERATION_ERROR", "Delete operation failed", {
                "type": delete_type,
                "id": item_id,
                "error": str(e),
                "principal": auth_context.get("principal")
            })
            self.logger.error(f"Delete operation failed: {e}")
            raise

    # -------------------------------------------------------------------------
    # Specific Delete Methods with Safety Checks
    # -------------------------------------------------------------------------

    def _delete_term_with_safety(self, term_name: str, force_delete: bool = False) -> Dict[str, Any]:
        """Delete a term with safety checks and dependency validation."""
        try:
            # Check if term exists
            term = self.dataplex_service.get_term(term_name, use_cache=False)
            if not term:
                raise ValueError(f"Term not found: {term_name}")

            # Safety checks unless forced
            if not force_delete:
                dependencies = self.check_deletion_dependencies("term", term_name)
                if dependencies["has_dependencies"]:
                    raise ValueError(
                        f"Term has dependencies that must be resolved first: {dependencies['summary']}"
                    )

            # Delegate to DataplexGlossaryService
            result = self.dataplex_service.delete_term(
                term_name,
                check_references=self.check_references_default,
                force=force_delete
            )

            return {
                "status": "deleted",
                "operation": "delete_term",
                "term_name": term_name,
                "dependencies_checked": not force_delete,
                "details": result
            }

        except Exception as e:
            self.logger.error(f"Error deleting term {term_name}: {e}")
            raise

    def _delete_category_with_safety(self, category_name: str, force_delete: bool = False) -> Dict[str, Any]:
        """Delete a category with safety checks for child categories and terms."""
        try:
            # Check if category exists
            category = self.dataplex_service.get_category(category_name)
            if not category:
                raise ValueError(f"Category not found: {category_name}")

            # Safety checks unless forced
            if not force_delete:
                dependencies = self.check_deletion_dependencies("category", category_name)
                if dependencies["has_dependencies"]:
                    raise ValueError(
                        f"Category has dependencies that must be resolved first: {dependencies['summary']}"
                    )

            # Delegate to DataplexGlossaryService
            result = self.dataplex_service.delete_category(category_name, force=force_delete)

            return {
                "status": "deleted",
                "operation": "delete_category",
                "category_name": category_name,
                "cascade_delete": force_delete,
                "details": result
            }

        except Exception as e:
            self.logger.error(f"Error deleting category {category_name}: {e}")
            raise

    def _delete_glossary_with_safety(self, glossary_id: str, force_delete: bool = False) -> Dict[str, Any]:
        """Delete entire glossary with comprehensive safety checks."""
        try:
            # Verify glossary ID matches configuration
            expected_glossary_id = self.config.get("GLOSSARY_ID")
            if glossary_id != expected_glossary_id:
                raise ValueError(f"Glossary ID mismatch. Expected: {expected_glossary_id}, provided: {glossary_id}")

            # Check if glossary exists
            glossary = self.dataplex_service.get_glossary(use_cache=False)
            if not glossary:
                raise ValueError("Glossary not found")

            # Comprehensive safety checks unless forced
            if not force_delete:
                dependencies = self.check_deletion_dependencies("glossary", glossary_id)
                if dependencies["has_dependencies"]:
                    raise ValueError(
                        f"Glossary has dependencies that must be resolved first: {dependencies['summary']}"
                    )

            # Require explicit confirmation for glossary deletion
            if self.require_confirmation and not force_delete:
                raise ValueError(
                    f"Glossary deletion requires explicit confirmation. Use force_delete=True and confirm_deletion='{glossary_id}'"
                )

            # Delegate to DataplexGlossaryService
            result = self.dataplex_service.delete_glossary(
                force=True,  # We've done our own safety checks
                confirm_deletion=glossary_id
            )

            return {
                "status": "deleted",
                "operation": "delete_glossary",
                "glossary_id": glossary_id,
                "force_delete": force_delete,
                "details": result
            }

        except Exception as e:
            self.logger.error(f"Error deleting glossary {glossary_id}: {e}")
            raise

    # -------------------------------------------------------------------------
    # Dependency Checking and Safety Validation
    # -------------------------------------------------------------------------

    def check_deletion_dependencies(self, item_type: str, item_id: str) -> Dict[str, Any]:
        """
        Check for dependencies that would be affected by deletion.
        Returns comprehensive dependency analysis.
        """
        try:
            self.audit_logger.info("DEPENDENCY_CHECK_START", f"Checking dependencies for {item_type}", {
                "type": item_type,
                "id": item_id
            })

            dependencies = {
                "has_dependencies": False,
                "dependency_count": 0,
                "summary": "",
                "details": {}
            }

            if item_type == "term":
                dependencies = self._check_term_dependencies(item_id)
            elif item_type == "category":
                dependencies = self._check_category_dependencies(item_id)
            elif item_type == "glossary":
                dependencies = self._check_glossary_dependencies(item_id)
            else:
                raise ValueError(f"Invalid item type for dependency check: {item_type}")

            self.audit_logger.info("DEPENDENCY_CHECK_COMPLETE", "Dependency check completed", {
                "type": item_type,
                "id": item_id,
                "has_dependencies": dependencies["has_dependencies"],
                "count": dependencies["dependency_count"]
            })

            return dependencies

        except Exception as e:
            self.audit_logger.error("DEPENDENCY_CHECK_ERROR", "Dependency check failed", {
                "type": item_type,
                "id": item_id,
                "error": str(e)
            })
            raise

    def _check_term_dependencies(self, term_name: str) -> Dict[str, Any]:
        """Check dependencies for a term (relationships, references)."""
        try:
            dependencies = {
                "has_dependencies": False,
                "dependency_count": 0,
                "summary": "",
                "details": {
                    "related_terms": [],
                    "synonym_references": [],
                    "asset_links": []
                }
            }

            # Get term relationships
            relationships = self.dataplex_service.get_term_relationships(term_name, use_cache=False)

            if relationships:
                related_terms = relationships.get("related_terms", [])
                synonyms = relationships.get("synonyms", [])

                if related_terms:
                    dependencies["details"]["related_terms"] = related_terms[:5]  # Limit for summary
                    dependencies["dependency_count"] += len(related_terms)

                if synonyms:
                    dependencies["details"]["synonym_references"] = synonyms[:5]
                    dependencies["dependency_count"] += len(synonyms)

            # Check for asset links (if available)
            try:
                # This would use AssetLinkManager once implemented
                # For now, placeholder
                dependencies["details"]["asset_links"] = []
            except Exception:
                pass

            # Set summary
            if dependencies["dependency_count"] > 0:
                dependencies["has_dependencies"] = True
                dependencies["summary"] = f"{dependencies['dependency_count']} relationships found"

            return dependencies

        except Exception as e:
            self.logger.error(f"Error checking term dependencies: {e}")
            return {"has_dependencies": True, "error": str(e)}

    def _check_category_dependencies(self, category_name: str) -> Dict[str, Any]:
        """Check dependencies for a category (child categories, terms)."""
        try:
            dependencies = {
                "has_dependencies": False,
                "dependency_count": 0,
                "summary": "",
                "details": {
                    "child_categories": [],
                    "terms_in_category": []
                }
            }

            # Get terms in this category
            terms_in_category = self.dataplex_service.list_terms(category_name=category_name, use_cache=False)
            if terms_in_category:
                dependencies["details"]["terms_in_category"] = [term.get("displayName") for term in
                                                                terms_in_category[:10]]
                dependencies["dependency_count"] += len(terms_in_category)

            # Check for child categories (would need category hierarchy analysis)
            # For now, placeholder - this would be implemented with proper category hierarchy
            dependencies["details"]["child_categories"] = []

            # Set summary
            if dependencies["dependency_count"] > 0:
                dependencies["has_dependencies"] = True
                dependencies["summary"] = f"{len(terms_in_category)} terms in category"

            return dependencies

        except Exception as e:
            self.logger.error(f"Error checking category dependencies: {e}")
            return {"has_dependencies": True, "error": str(e)}

    def _check_glossary_dependencies(self, glossary_id: str) -> Dict[str, Any]:
        """Check dependencies for entire glossary (all categories and terms)."""
        try:
            dependencies = {
                "has_dependencies": False,
                "dependency_count": 0,
                "summary": "",
                "details": {
                    "total_categories": 0,
                    "total_terms": 0,
                    "categories": [],
                    "sample_terms": []
                }
            }

            # Get all categories
            categories = self.dataplex_service.list_categories(include_hierarchy=False)
            if categories:
                dependencies["details"]["total_categories"] = len(categories)
                dependencies["details"]["categories"] = [cat.get("displayName") for cat in categories[:5]]
                dependencies["dependency_count"] += len(categories)

            # Get all terms
            terms = self.dataplex_service.list_terms(use_cache=False)
            if terms:
                dependencies["details"]["total_terms"] = len(terms)
                dependencies["details"]["sample_terms"] = [term.get("displayName") for term in terms[:5]]
                dependencies["dependency_count"] += len(terms)

            # Set summary
            if dependencies["dependency_count"] > 0:
                dependencies["has_dependencies"] = True
                dependencies["summary"] = f"{len(categories)} categories, {len(terms)} terms"

            return dependencies

        except Exception as e:
            self.logger.error(f"Error checking glossary dependencies: {e}")
            return {"has_dependencies": True, "error": str(e)}

    # -------------------------------------------------------------------------
    # Batch Delete Operations
    # -------------------------------------------------------------------------

    def bulk_delete_terms(self, term_list: List[str], force: bool = False) -> Dict[str, Any]:
        """Delete multiple terms in batch with proper error handling."""
        try:
            if len(term_list) > self.max_batch_size:
                raise ValueError(f"Batch size exceeds maximum allowed: {self.max_batch_size}")

            self.audit_logger.warning("BULK_DELETE_START", "Starting bulk term deletion", {
                "term_count": len(term_list),
                "force": force
            })

            results = {
                "total_requested": len(term_list),
                "successful_deletions": [],
                "failed_deletions": [],
                "skipped": []
            }

            for term_name in term_list:
                try:
                    # Delete individual term
                    delete_result = self._delete_term_with_safety(term_name, force)
                    results["successful_deletions"].append({
                        "term_name": term_name,
                        "status": "deleted"
                    })
                except Exception as e:
                    results["failed_deletions"].append({
                        "term_name": term_name,
                        "error": str(e)
                    })
                    self.logger.warning(f"Failed to delete term {term_name}: {e}")

            results["success_count"] = len(results["successful_deletions"])
            results["failure_count"] = len(results["failed_deletions"])

            self.audit_logger.warning("BULK_DELETE_COMPLETE", "Bulk deletion completed", {
                "total": results["total_requested"],
                "successful": results["success_count"],
                "failed": results["failure_count"]
            })

            return results

        except Exception as e:
            self.audit_logger.error("BULK_DELETE_ERROR", "Bulk deletion failed", {
                "error": str(e),
                "term_count": len(term_list)
            })
            raise

    # -------------------------------------------------------------------------
    # Security and Validation
    # -------------------------------------------------------------------------

    def _validate_delete_permissions(self, auth_context: Dict[str, Any], delete_type: str, item_id: str):
        """Validate that the user has permission to perform delete operations."""
        if not self.delete_enabled:
            raise ValueError("Delete operations are disabled by configuration")

        # Additional security checks could be added here
        principal = auth_context.get("principal")
        if not principal:
            raise ValueError("Authentication required for delete operations")

        self.logger.info(f"Delete permission validated for {principal}: {delete_type}({item_id})")

    # -------------------------------------------------------------------------
    # Health and Status
    # -------------------------------------------------------------------------

    def get_delete_health(self) -> Dict[str, Any]:
        """Get delete manager health status."""
        return {
            "status": "healthy" if self.delete_enabled else "disabled",
            "delete_operations_enabled": self.delete_enabled,
            "require_confirmation": self.require_confirmation,
            "max_batch_size": self.max_batch_size,
            "check_references_default": self.check_references_default,
            "dataplex_service_available": self.dataplex_service is not None
        }