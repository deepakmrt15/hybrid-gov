# glossaryservice/service/dataplex/dataplex_glossary_service.py -
"""
DataplexGlossaryService - Lightweight Orchestration Layer (REFACTORED)

This is now a clean orchestration service that delegates all work to specialized handlers:
- GlossaryHandler: Core glossary CRUD
- CategoryHandler: Category hierarchy management
- TermHandler: Term CRUD with relationships
- SearchHandler: Advanced search operations
- CacheManager: Performance optimization
- DataplexClientHelper: Client management

No longer a monolithic 1000-line file - just clean delegation and integration.
"""

from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime

# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger

# Import our modular handlers
from glossaryservice.service.helpers.dataplex_client_helper import DataplexClientHelper
from glossaryservice.service.utils.cache_manager import CacheManager
from glossaryservice.service.handlers.glossary_handler import GlossaryHandler
from glossaryservice.service.handlers.category_handler import CategoryHandler
from glossaryservice.service.handlers.term_handler import TermHandler
from glossaryservice.service.handlers.search_handler import SearchHandler


class DataplexGlossaryService:
    """
    Lightweight orchestration service for business vocabulary management.
    Delegates all operations to specialized handlers while providing a unified interface.
    """

    def __init__(self, config: Dict[str, Any], logger_inst, audit_logger: AuditLogger):
        """Initialize with configuration and create all handler instances."""
        self.config = config
        self.logger = logger_inst or setup_logger("dataplex_glossary_service")
        self.audit_logger = audit_logger

        # Extract key configuration for quick access
        self.project_id = config.get("PROJECT_ID")
        self.location = config.get("LOCATION")
        self.glossary_id = config.get("GLOSSARY_ID")

        self.logger.info("Initializing DataplexGlossaryService with modular architecture...")

        try:
            # Initialize foundation components
            self.client_helper = DataplexClientHelper(config, logger_inst, audit_logger)
            self.cache_manager = CacheManager(logger_inst, audit_logger, config)

            # Initialize specialized handlers
            self.glossary_handler = GlossaryHandler(self.client_helper, self.cache_manager, logger_inst, audit_logger)
            self.category_handler = CategoryHandler(self.client_helper, logger_inst, audit_logger)
            self.term_handler = TermHandler(self.client_helper, self.cache_manager, logger_inst, audit_logger)
            self.search_handler = SearchHandler(self.client_helper, self.cache_manager, logger_inst, audit_logger)

            # Validate configuration
            config_validation = self.client_helper.validate_configuration()
            if config_validation["status"] != "valid":
                raise ValueError(f"Configuration validation failed: {config_validation['errors']}")

            self.logger.info("✅ DataplexGlossaryService initialized successfully with modular handlers")
            self.audit_logger.info("SERVICE_INIT", "DataplexGlossaryService initialized", {
                "project_id": self.project_id,
                "glossary_id": self.glossary_id,
                "handlers": ["glossary", "category", "term", "search"],
                "architecture": "modular"
            })

        except Exception as e:
            self.logger.error(f"Failed to initialize DataplexGlossaryService: {e}")
            self.audit_logger.error("SERVICE_INIT_ERROR", "Service initialization failed", {
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Glossary Management (Delegate to GlossaryHandler)
    # -------------------------------------------------------------------------

    def create_glossary(self, display_name: str = None, description: str = None, labels: Dict[str, str] = None) -> Dict[
        str, Any]:
        """Create the main business glossary if it doesn't exist."""
        return self.glossary_handler.create_glossary(display_name, description, labels)

    def get_glossary(self, use_cache: bool = True) -> Optional[Dict[str, Any]]:
        """Get the business glossary details."""
        return self.glossary_handler.get_glossary(use_cache)

    def update_glossary(self, display_name: str = None, description: str = None, labels: Dict[str, str] = None) -> Dict[
        str, Any]:
        """Update glossary properties."""
        return self.glossary_handler.update_glossary(display_name, description, labels)

    def delete_glossary(self, force: bool = False, confirm_deletion: str = None) -> Dict[str, Any]:
        """Delete the business glossary (dangerous operation)."""
        return self.glossary_handler.delete_glossary(force, confirm_deletion)

    def glossary_exists(self, use_cache: bool = True) -> bool:
        """Check if the business glossary exists."""
        return self.glossary_handler.glossary_exists(use_cache)

    def ensure_glossary_exists(self, auto_create: bool = True) -> Dict[str, Any]:
        """Ensure the main glossary exists, optionally creating it."""
        return self.glossary_handler.ensure_glossary_exists(auto_create)

    # -------------------------------------------------------------------------
    # Category Management (Delegate to CategoryHandler)
    # -------------------------------------------------------------------------

    def create_categories_from_csv_rows(self, csv_rows: List[Dict[str, str]], dry_run: bool = False) -> Dict[str, Any]:
        """Create category hierarchy from CSV rows using existing utility functions."""
        return self.category_handler.create_categories_from_csv_rows(csv_rows, dry_run)

    def create_categories_from_hierarchy(self, category_hierarchy: Dict[str, Optional[str]], dry_run: bool = False) -> \
    Dict[str, Any]:
        """Create categories from a pre-built hierarchy dictionary."""
        return self.category_handler.create_categories_from_hierarchy_dict(category_hierarchy, dry_run)

    def create_category(self, category_name: str, parent_category: Optional[str] = None, description: str = None) -> \
    Dict[str, Any]:
        """Create a single category with optional parent."""
        return self.category_handler.create_category(category_name, parent_category, description)

    def get_category(self, category_name: str) -> Optional[Dict[str, Any]]:
        """Get a specific category by name."""
        return self.category_handler.get_category(category_name)

    def list_categories(self, include_hierarchy: bool = True) -> List[Dict[str, Any]]:
        """List all categories in the glossary."""
        return self.category_handler.list_categories(include_hierarchy)

    def update_category(self, category_name: str, display_name: str = None, description: str = None) -> Dict[str, Any]:
        """Update a category's properties."""
        return self.category_handler.update_category(category_name, display_name, description)

    def delete_category(self, category_name: str, force: bool = False) -> Dict[str, Any]:
        """Delete a category and optionally its child categories/terms."""
        return self.category_handler.delete_category(category_name, force)

    def analyze_category_hierarchy(self, csv_rows: List[Dict[str, str]]) -> Dict[str, Any]:
        """Analyze category hierarchy from CSV without creating anything."""
        return self.category_handler.analyze_category_hierarchy(csv_rows)

    # -------------------------------------------------------------------------
    # Term Management (Delegate to TermHandler)
    # -------------------------------------------------------------------------

    def create_term(
            self,
            term_name: str,
            description: str,
            category_name: Optional[str] = None,
            synonyms: List[str] = None,
            related_terms: List[str] = None,
            labels: Dict[str, str] = None,
            validate_relationships: bool = True
    ) -> Dict[str, Any]:
        """Create a business term with relationships."""
        return self.term_handler.create_term(
            term_name, description, category_name, synonyms, related_terms, labels, validate_relationships
        )

    def create_terms_batch(self, terms_data: List[Dict[str, Any]], batch_size: int = None, validate_all: bool = True) -> \
    Dict[str, Any]:
        """Create multiple terms in batches with proper error handling."""
        return self.term_handler.create_terms_batch(terms_data, batch_size, validate_all)

    def get_term(self, term_name: str, use_cache: bool = True, include_relationships: bool = True) -> Optional[
        Dict[str, Any]]:
        """Get a specific term by name."""
        return self.term_handler.get_term(term_name, use_cache, include_relationships)

    def list_terms(self, category_name: Optional[str] = None, include_relationships: bool = True,
                   use_cache: bool = True) -> List[Dict[str, Any]]:
        """List terms, optionally filtered by category."""
        return self.term_handler.list_terms(category_name, include_relationships, use_cache)

    def update_term(
            self,
            term_name: str,
            description: Optional[str] = None,
            synonyms: Optional[List[str]] = None,
            related_terms: Optional[List[str]] = None,
            labels: Optional[Dict[str, str]] = None,
            validate_relationships: bool = True
    ) -> Dict[str, Any]:
        """Update an existing term."""
        return self.term_handler.update_term(term_name, description, synonyms, related_terms, labels,
                                             validate_relationships)

    def delete_term(self, term_name: str, check_references: bool = True, force: bool = False) -> Dict[str, Any]:
        """Delete a term."""
        return self.term_handler.delete_term(term_name, check_references, force)

    def get_term_relationships(self, term_name: str, use_cache: bool = True) -> Dict[str, Any]:
        """Get detailed relationship information for a term."""
        return self.term_handler.get_term_relationships(term_name, use_cache)

    def add_synonym(self, term_name: str, synonym: str) -> Dict[str, Any]:
        """Add a synonym to an existing term."""
        return self.term_handler.add_synonym(term_name, synonym)

    def remove_synonym(self, term_name: str, synonym: str) -> Dict[str, Any]:
        """Remove a synonym from an existing term."""
        return self.term_handler.remove_synonym(term_name, synonym)

    def add_related_term(self, term_name: str, related_term: str, bidirectional: bool = True) -> Dict[str, Any]:
        """Add a related term relationship."""
        return self.term_handler.add_related_term(term_name, related_term, bidirectional)

    # -------------------------------------------------------------------------
    # Search Operations (Delegate to SearchHandler)
    # -------------------------------------------------------------------------

    def search_terms(
            self,
            query: str,
            category_filter: Optional[str] = None,
            include_synonyms: bool = True,
            include_related: bool = True,
            limit: int = None,
            use_fuzzy: bool = None
    ) -> List[Dict[str, Any]]:
        """Search for terms across the business vocabulary."""
        return self.search_handler.search_terms(query, category_filter, include_synonyms, include_related, limit,
                                                use_fuzzy)

    def search_categories(self, query: str, limit: int = None, use_fuzzy: bool = None) -> List[Dict[str, Any]]:
        """Search for categories by name or description."""
        return self.search_handler.search_categories(query, limit, use_fuzzy)

    def search_all(self, query: str, limit: int = None, sort_by: str = "relevance") -> Dict[str, Any]:
        """Search across all business vocabulary (terms and categories)."""
        return self.search_handler.search_all(query, limit, sort_by)

    def search_by_labels(self, label_filters: Dict[str, str], match_all: bool = True, limit: int = None) -> List[
        Dict[str, Any]]:
        """Search for terms by their labels."""
        return self.search_handler.search_by_labels(label_filters, match_all, limit)

    def search_terms_by_category(self, category_name: str, include_subcategories: bool = True, limit: int = None) -> \
    List[Dict[str, Any]]:
        """Search for all terms within a specific category."""
        return self.search_handler.search_terms_by_category(category_name, include_subcategories, limit)

    def get_search_suggestions(self, partial_query: str, suggestion_types: List[str] = None, limit: int = 10) -> Dict[
        str, Any]:
        """Get search suggestions for auto-complete functionality."""
        return self.search_handler.get_search_suggestions(partial_query, suggestion_types, limit)

    # -------------------------------------------------------------------------
    # Integration Points (for other managers like AssetLinkManager)
    # -------------------------------------------------------------------------

    def get_term_for_linking(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Get term information specifically for asset linking."""
        return self.term_handler.get_term_for_linking(term_name)

    def validate_term_exists(self, term_name: str, use_cache: bool = True) -> bool:
        """Validate that a term exists (for asset linking validation)."""
        return self.term_handler.term_exists(term_name, use_cache)

    def get_terms_for_category(self, category_name: str) -> List[Dict[str, Any]]:
        """Get all terms in a category (for bulk operations)."""
        return self.term_handler.get_terms_for_category(category_name)

    def get_glossary_for_operations(self) -> str:
        """Get glossary resource name for operations by other handlers."""
        return self.glossary_handler.get_glossary_for_operations()

    # -------------------------------------------------------------------------
    # Comprehensive Status and Health Monitoring
    # -------------------------------------------------------------------------

    def get_service_health(self) -> Dict[str, Any]:
        """Get comprehensive health status of the entire service."""
        try:
            health_result = {
                "service": "DataplexGlossaryService",
                "architecture": "modular",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "overall_status": "healthy",
                "components": {}
            }

            # Check client helper health
            try:
                client_health = self.client_helper.comprehensive_health_check()
                health_result["components"]["client_helper"] = client_health
                if client_health["overall_status"] != "healthy":
                    health_result["overall_status"] = "degraded"
            except Exception as e:
                health_result["components"]["client_helper"] = {"status": "unhealthy", "error": str(e)}
                health_result["overall_status"] = "unhealthy"

            # Check cache manager health
            try:
                cache_health = self.cache_manager.get_cache_health()
                health_result["components"]["cache_manager"] = cache_health
                if cache_health["status"] != "healthy":
                    health_result["overall_status"] = "degraded"
            except Exception as e:
                health_result["components"]["cache_manager"] = {"status": "unhealthy", "error": str(e)}

            # Check handler health
            try:
                health_result["components"]["glossary_handler"] = self.glossary_handler.get_glossary_health()
                health_result["components"]["category_handler"] = self.category_handler.get_handler_status()
                health_result["components"]["term_handler"] = self.term_handler.get_handler_status()
                health_result["components"]["search_handler"] = self.search_handler.get_handler_status()
            except Exception as e:
                health_result["components"]["handlers"] = {"status": "unhealthy", "error": str(e)}
                health_result["overall_status"] = "degraded"

            return health_result

        except Exception as e:
            return {
                "service": "DataplexGlossaryService",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "overall_status": "error",
                "error": str(e)
            }

    def get_service_stats(self) -> Dict[str, Any]:
        """Get comprehensive statistics about the service."""
        try:
            stats = {
                "service": "DataplexGlossaryService",
                "architecture": "modular",
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }

            # Glossary stats
            try:
                stats["glossary"] = self.glossary_handler.get_glossary_stats()
            except Exception as e:
                stats["glossary"] = {"error": str(e)}

            # Cache stats
            try:
                stats["cache"] = self.cache_manager.get_stats()
            except Exception as e:
                stats["cache"] = {"error": str(e)}

            # Handler stats
            try:
                stats["handlers"] = {
                    "category": self.category_handler.get_handler_status(),
                    "term": self.term_handler.get_handler_status(),
                    "search": self.search_handler.get_handler_status()
                }
            except Exception as e:
                stats["handlers"] = {"error": str(e)}

            # Configuration summary
            stats["configuration"] = {
                "project_id": self.project_id,
                "location": self.location,
                "glossary_id": self.glossary_id,
                "cache_enabled": True,
                "fuzzy_search_available": self.search_handler.enable_fuzzy_search
            }

            return stats

        except Exception as e:
            return {
                "service": "DataplexGlossaryService",
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }

    def get_service_capabilities(self) -> Dict[str, Any]:
        """Get detailed capabilities of the service."""
        try:
            return {
                "service": "DataplexGlossaryService",
                "architecture": "modular",
                "version": "2.0.0",  # Modular version
                "capabilities": {
                    "glossary_management": {
                        "create": True,
                        "read": True,
                        "update": True,
                        "delete": True,
                        "validation": True,
                        "health_checks": True
                    },
                    "category_management": {
                        "hierarchical_creation": True,
                        "csv_import": True,
                        "validation": True,
                        "dependency_checking": True,
                        "bulk_operations": True
                    },
                    "term_management": {
                        "crud_operations": True,
                        "synonyms": True,
                        "related_terms": True,
                        "labels": True,
                        "batch_operations": True,
                        "relationship_validation": True
                    },
                    "search_operations": self.search_handler.get_search_capabilities(),
                    "performance": {
                        "caching": True,
                        "batch_processing": True,
                        "result_optimization": True
                    },
                    "integration": {
                        "asset_linking_support": True,
                        "external_manager_hooks": True,
                        "audit_logging": True
                    }
                }
            }

        except Exception as e:
            return {
                "service": "DataplexGlossaryService",
                "error": str(e)
            }

    # -------------------------------------------------------------------------
    # Cache Management Operations
    # -------------------------------------------------------------------------

    def invalidate_cache(self, cache_type: str = "all") -> Dict[str, Any]:
        """Invalidate caches across the service."""
        try:
            if cache_type == "all":
                # Clear all caches
                cleared_counts = {}
                for cache_type_enum in self.cache_manager.CacheType:
                    cleared = self.cache_manager.clear(cache_type_enum)
                    cleared_counts[cache_type_enum.value] = cleared

                total_cleared = sum(cleared_counts.values())

                self.audit_logger.info("CACHE_INVALIDATE_ALL", "All caches invalidated", {
                    "cleared_counts": cleared_counts,
                    "total_cleared": total_cleared
                })

                return {
                    "status": "success",
                    "cache_type": "all",
                    "cleared_counts": cleared_counts,
                    "total_cleared": total_cleared
                }

            elif cache_type == "search":
                self.search_handler.invalidate_search_cache()
                return {"status": "success", "cache_type": "search"}

            elif cache_type == "glossary":
                self.glossary_handler.invalidate_glossary_cache()
                return {"status": "success", "cache_type": "glossary"}

            else:
                return {"status": "error", "message": f"Unknown cache type: {cache_type}"}

        except Exception as e:
            self.audit_logger.error("CACHE_INVALIDATE_ERROR", "Cache invalidation failed", {
                "cache_type": cache_type,
                "error": str(e)
            })
            return {"status": "error", "error": str(e)}

    def get_cache_status(self) -> Dict[str, Any]:
        """Get status of all caches."""
        try:
            return {
                "cache_manager": self.cache_manager.get_cache_health(),
                "search_cache_enabled": self.search_handler.cache_search_results,
                "overall_cache_enabled": True
            }
        except Exception as e:
            return {"error": str(e)}

    # -------------------------------------------------------------------------
    # Validation and Maintenance
    # -------------------------------------------------------------------------

    def validate_service_configuration(self) -> Dict[str, Any]:
        """Validate the entire service configuration."""
        try:
            validation_result = {
                "status": "valid",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "components": {}
            }

            # Validate client helper configuration
            client_validation = self.client_helper.validate_configuration()
            validation_result["components"]["client_helper"] = client_validation

            if client_validation["status"] != "valid":
                validation_result["status"] = "invalid"

            # Validate glossary
            glossary_validation = self.glossary_handler.validate_glossary()
            validation_result["components"]["glossary"] = glossary_validation

            if glossary_validation["status"] != "valid":
                validation_result["status"] = "invalid"

            return validation_result

        except Exception as e:
            return {
                "status": "error",
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }

    def perform_maintenance(self, operations: List[str] = None) -> Dict[str, Any]:
        """Perform maintenance operations."""
        try:
            operations = operations or ["cache_cleanup", "validate_config"]
            results = {}

            if "cache_cleanup" in operations:
                # Perform cache cleanup
                cleanup_result = self.cache_manager.cleanup_expired()
                results["cache_cleanup"] = {
                    "status": "completed",
                    "expired_entries_removed": cleanup_result
                }

            if "validate_config" in operations:
                # Validate configuration
                validation_result = self.validate_service_configuration()
                results["config_validation"] = validation_result

            if "health_check" in operations:
                # Perform health check
                health_result = self.get_service_health()
                results["health_check"] = health_result

            return {
                "status": "completed",
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "operations": operations,
                "results": results
            }

        except Exception as e:
            self.audit_logger.error("MAINTENANCE_ERROR", "Maintenance operation failed", {
                "operations": operations,
                "error": str(e)
            })
            return {
                "status": "error",
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }

    # -------------------------------------------------------------------------
    # Legacy Compatibility Methods
    # -------------------------------------------------------------------------

    def health_check(self) -> Dict[str, Any]:
        """Legacy health check method - delegates to get_service_health()."""
        health = self.get_service_health()
        return {
            "status": health.get("overall_status", "unknown"),
            "details": health
        }

    def get_glossary_stats(self) -> Dict[str, Any]:
        """Legacy method - delegates to get_service_stats()."""
        stats = self.get_service_stats()
        return stats.get("glossary", {})

    # -------------------------------------------------------------------------
    # String Representation
    # -------------------------------------------------------------------------

    def __str__(self) -> str:
        """String representation for debugging."""
        return f"DataplexGlossaryService(project={self.project_id}, glossary={self.glossary_id}, architecture=modular)"

    def __repr__(self) -> str:
        """Detailed representation for debugging."""
        return (f"DataplexGlossaryService("
                f"project_id='{self.project_id}', "
                f"location='{self.location}', "
                f"glossary_id='{self.glossary_id}', "
                f"handlers=['glossary', 'category', 'term', 'search'], "
                f"cache_enabled=True)")