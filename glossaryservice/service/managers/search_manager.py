# glossaryservice/service/managers/search_manager.py
"""
SearchManager - Business Logic Layer for Glossary Search Operations.
Thin wrapper around DataplexGlossaryService search handlers with business logic.
Handles search orchestration, result filtering, and analytics.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime
import time

from auditloggingservice.audit_logger import AuditLogger

class SearchManager:
    """
    Business logic manager for glossary search operations.
    Delegates to DataplexGlossaryService handlers while adding business logic.
    """

    def __init__(self, config: Dict[str, Any], logger, audit_logger: AuditLogger, dataplex_service):
        """
        Initialize SearchManager with dependencies.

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

        # Search configuration
        self.default_limit = int(config.get("DEFAULT_SEARCH_LIMIT", 50))
        self.max_limit = int(config.get("MAX_SEARCH_LIMIT", 1000))
        self.enable_fuzzy = config.get("ENABLE_FUZZY_SEARCH", "true").lower() == "true"
        self.enable_analytics = config.get("ENABLE_SEARCH_ANALYTICS", "true").lower() == "true"

        self.logger.info("✅ SearchManager initialized successfully")
        self.audit_logger.info("SEARCH_MANAGER_INIT", "Search Manager initialized", {
            "default_limit": self.default_limit,
            "max_limit": self.max_limit,
            "fuzzy_enabled": self.enable_fuzzy
        })

    # -------------------------------------------------------------------------
    # Main Search Orchestration Methods
    # -------------------------------------------------------------------------

    def search_glossary(
            self,
            auth_context: Dict[str, Any],
            query: str,
            search_type: str = "all",
            limit: int = None
    ) -> Dict[str, Any]:
        """
        Main search orchestration method called by orchestrator.
        Handles search request validation, execution, and result formatting.
        """
        try:
            start_time = time.time()

            # Validate and normalize parameters
            validated_params = self._validate_search_params(query, search_type, limit)
            query = validated_params["query"]
            search_type = validated_params["search_type"]
            limit = validated_params["limit"]

            self.audit_logger.info("SEARCH_START", "Starting search operation", {
                "query": query,
                "type": search_type,
                "limit": limit,
                "principal": auth_context.get("principal")
            })

            # Execute search based on type
            if search_type == "all":
                results = self._search_all_types(query, limit)
            elif search_type == "term":
                results = self._search_terms_only(query, limit)
            elif search_type == "category":
                results = self._search_categories_only(query, limit)
            elif search_type == "glossary":
                results = self._search_glossary_metadata(query, limit)
            else:
                raise ValueError(f"Invalid search type: {search_type}")

            # Calculate execution time
            execution_time = round((time.time() - start_time) * 1000, 2)

            # Format final response
            formatted_results = self._format_search_results(
                results, query, search_type, limit, execution_time, auth_context
            )

            self.audit_logger.info("SEARCH_SUCCESS", "Search completed successfully", {
                "query": query,
                "results_count": formatted_results.get("total_found", 0),
                "execution_time_ms": execution_time,
                "principal": auth_context.get("principal")
            })

            return formatted_results

        except Exception as e:
            self.audit_logger.error("SEARCH_ERROR", "Search operation failed", {
                "query": query,
                "error": str(e),
                "principal": auth_context.get("principal")
            })
            self.logger.error(f"Search operation failed: {e}")
            raise

    def advanced_search(
            self,
            auth_context: Dict[str, Any],
            search_criteria: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Advanced search with multiple criteria and filters.
        """
        try:
            self.audit_logger.info("ADVANCED_SEARCH_START", "Starting advanced search", {
                "criteria": search_criteria,
                "principal": auth_context.get("principal")
            })

            # Extract search criteria
            query = search_criteria.get("query", "")
            category_filter = search_criteria.get("category_filter")
            label_filters = search_criteria.get("label_filters", {})
            include_synonyms = search_criteria.get("include_synonyms", True)
            include_related = search_criteria.get("include_related", True)
            limit = search_criteria.get("limit", self.default_limit)

            results = []

            # Execute different search strategies
            if label_filters:
                # Search by labels
                label_results = self.dataplex_service.search_by_labels(
                    label_filters,
                    match_all=search_criteria.get("match_all_labels", True),
                    limit=limit
                )
                results.extend(label_results)

            if query:
                # Search by query with filters
                term_results = self.dataplex_service.search_terms(
                    query, category_filter, include_synonyms, include_related, limit, self.enable_fuzzy
                )
                results.extend(term_results)

            # Remove duplicates and apply final limit
            unique_results = self._deduplicate_results(results)[:limit]

            return {
                "status": "success",
                "search_type": "advanced",
                "criteria": search_criteria,
                "results": unique_results,
                "total_found": len(unique_results),
                "principal": auth_context.get("principal")
            }

        except Exception as e:
            self.audit_logger.error("ADVANCED_SEARCH_ERROR", "Advanced search failed", {
                "criteria": search_criteria,
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Specialized Search Methods
    # -------------------------------------------------------------------------

    def _search_all_types(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """Search across all types (terms, categories, glossary metadata)."""
        try:
            # Use DataplexGlossaryService search_all method
            all_results = self.dataplex_service.search_all(query, limit, sort_by="relevance")

            # Return results from the search_all method
            return all_results.get("results", [])

        except Exception as e:
            self.logger.error(f"Error in search_all_types: {e}")
            raise

    def _search_terms_only(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """Search only in terms."""
        try:
            return self.dataplex_service.search_terms(
                query,
                category_filter=None,
                include_synonyms=True,
                include_related=True,
                limit=limit,
                use_fuzzy=self.enable_fuzzy
            )
        except Exception as e:
            self.logger.error(f"Error in search_terms_only: {e}")
            raise

    def _search_categories_only(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """Search only in categories."""
        try:
            return self.dataplex_service.search_categories(
                query,
                limit=limit,
                use_fuzzy=self.enable_fuzzy
            )
        except Exception as e:
            self.logger.error(f"Error in search_categories_only: {e}")
            raise

    def _search_glossary_metadata(self, query: str, limit: int) -> List[Dict[str, Any]]:
        """Search in glossary metadata (description, etc.)."""
        try:
            # Get glossary info and check if query matches
            glossary_info = self.dataplex_service.get_glossary(use_cache=True)

            if not glossary_info:
                return []

            # Simple text matching in glossary metadata
            query_lower = query.lower()
            matches = []

            # Check display name
            display_name = glossary_info.get("displayName", "")
            if query_lower in display_name.lower():
                matches.append({
                    "type": "glossary",
                    "name": display_name,
                    "description": glossary_info.get("description", ""),
                    "match_type": "display_name"
                })

            # Check description
            description = glossary_info.get("description", "")
            if query_lower in description.lower() and display_name.lower() != query_lower:
                matches.append({
                    "type": "glossary",
                    "name": display_name,
                    "description": description,
                    "match_type": "description"
                })

            return matches[:limit]

        except Exception as e:
            self.logger.error(f"Error in search_glossary_metadata: {e}")
            raise

    # -------------------------------------------------------------------------
    # Search Utilities and Helpers
    # -------------------------------------------------------------------------

    def _validate_search_params(self, query: str, search_type: str, limit: Optional[int]) -> Dict[str, Any]:
        """Validate and normalize search parameters."""
        # Clean query
        if not query or not query.strip():
            raise ValueError("Search query cannot be empty")

        clean_query = query.strip()

        # Validate search type
        valid_types = ["all", "term", "category", "glossary"]
        if search_type not in valid_types:
            raise ValueError(f"Invalid search type '{search_type}'. Must be one of: {valid_types}")

        # Validate and set limit
        if limit is None:
            limit = self.default_limit
        elif limit <= 0:
            raise ValueError("Search limit must be positive")
        elif limit > self.max_limit:
            limit = self.max_limit
            self.logger.warning(f"Search limit capped at {self.max_limit}")

        return {
            "query": clean_query,
            "search_type": search_type,
            "limit": limit
        }

    def _deduplicate_results(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove duplicate results based on name/id."""
        seen = set()
        unique_results = []

        for result in results:
            # Use name or displayName as deduplication key
            key = result.get("name") or result.get("displayName") or str(result)
            if key not in seen:
                seen.add(key)
                unique_results.append(result)

        return unique_results

    def _format_search_results(
            self,
            results: List[Dict[str, Any]],
            query: str,
            search_type: str,
            limit: int,
            execution_time: float,
            auth_context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Format search results into standardized response."""
        return {
            "status": "success",
            "query": query,
            "search_type": search_type,
            "limit": limit,
            "results": results,
            "total_found": len(results),
            "execution_time_ms": execution_time,
            "principal": auth_context.get("principal"),
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "fuzzy_enabled": self.enable_fuzzy
        }

    # -------------------------------------------------------------------------
    # Search Analytics (if enabled)
    # -------------------------------------------------------------------------

    def get_search_analytics(self, auth_context: Dict[str, Any], time_range: str = "24h") -> Dict[str, Any]:
        """Get search analytics and usage patterns."""
        if not self.enable_analytics:
            return {
                "status": "disabled",
                "message": "Search analytics are disabled"
            }

        try:
            # Placeholder for analytics - would integrate with audit logs
            self.audit_logger.info("SEARCH_ANALYTICS_REQUEST", "Search analytics requested", {
                "time_range": time_range,
                "principal": auth_context.get("principal")
            })

            return {
                "status": "success",
                "time_range": time_range,
                "analytics": {
                    "total_searches": 0,
                    "popular_queries": [],
                    "search_types_breakdown": {},
                    "average_execution_time": 0
                },
                "message": "Analytics implementation pending"
            }

        except Exception as e:
            self.audit_logger.error("SEARCH_ANALYTICS_ERROR", "Search analytics failed", {
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Health and Status
    # -------------------------------------------------------------------------

    def get_search_health(self) -> Dict[str, Any]:
        """Get search manager health status."""
        try:
            # Test basic search functionality
            test_result = self.dataplex_service.search_terms("test", limit=1)
            search_healthy = True
        except Exception as e:
            search_healthy = False
            self.logger.warning(f"Search health check failed: {e}")

        return {
            "status": "healthy" if search_healthy else "unhealthy",
            "search_service_available": search_healthy,
            "fuzzy_search_enabled": self.enable_fuzzy,
            "analytics_enabled": self.enable_analytics,
            "default_limit": self.default_limit,
            "max_limit": self.max_limit
        }