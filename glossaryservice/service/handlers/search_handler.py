# glossaryservice/service/handlers/search_handler.py
"""
SearchHandler - Advanced Search Operations Across Business Vocabulary

Handles comprehensive search functionality including:
- Terms, categories, and global search
- Fuzzy matching and relevance scoring
- Result ranking and filtering
- Search result caching and optimization
- Auto-complete and suggestions
- Cross-reference discovery
"""

import time
from typing import Dict, List, Any, Optional, Set, Tuple
from datetime import datetime
import re

# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger
from common.utils.string_utils import sanitize_id, safe_tensor_to_string

# Import fuzzy matching if available
try:
    from rapidfuzz import fuzz, process

    FUZZY_MATCHING_AVAILABLE = True
except ImportError:
    FUZZY_MATCHING_AVAILABLE = False

# Import our helper modules
from glossaryservice.service.helpers.dataplex_client_helper import DataplexClientHelper
from glossaryservice.service.utils.cache_manager import CacheManager, CacheType


class SearchHandler:
    """
    Handler for advanced search operations across business vocabulary.
    Provides intelligent search with ranking, filtering, and caching.
    """

    def __init__(self, client_helper: DataplexClientHelper, cache_manager: CacheManager, logger_inst,
                 audit_logger: AuditLogger):
        """Initialize with client helper, cache manager, and shared logging."""
        self.client_helper = client_helper
        self.cache_manager = cache_manager
        self.logger = logger_inst or setup_logger("search_handler")
        self.audit_logger = audit_logger

        # Configuration
        self.config = client_helper.config
        self.enable_fuzzy_search = FUZZY_MATCHING_AVAILABLE and self.config.get("ENABLE_FUZZY_SEARCH",
                                                                                "true").lower() == "true"
        self.enable_semantic_search = self.config.get("ENABLE_SEMANTIC_SEARCH", "false").lower() == "true"
        self.default_search_limit = int(self.config.get("DEFAULT_SEARCH_LIMIT", 50))
        self.max_search_limit = int(self.config.get("MAX_SEARCH_LIMIT", 1000))

        # Fuzzy search configuration
        self.fuzzy_threshold = int(self.config.get("FUZZY_SEARCH_THRESHOLD", 70))  # 70% similarity
        self.exact_match_boost = int(self.config.get("EXACT_MATCH_BOOST", 100))

        # Search result caching
        self.cache_search_results = self.config.get("CACHE_SEARCH_RESULTS", "true").lower() == "true"
        self.search_cache_ttl = int(self.config.get("SEARCH_CACHE_TTL", 120))  # 2 minutes

        self.logger.debug("SearchHandler initialized with fuzzy_search=%s, semantic_search=%s",
                          self.enable_fuzzy_search, self.enable_semantic_search)

    # -------------------------------------------------------------------------
    # Main Search Operations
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
        """
        Search for terms across the business vocabulary.

        Args:
            query: Search query string
            category_filter: Optional category to filter by
            include_synonyms: Whether to search in synonyms
            include_related: Whether to search in related terms
            limit: Maximum results to return
            use_fuzzy: Whether to use fuzzy matching (None for auto-detect)
        """
        try:
            limit = limit or self.default_search_limit
            use_fuzzy = use_fuzzy if use_fuzzy is not None else self.enable_fuzzy_search

            # Check cache first
            cache_key = self._build_search_cache_key("terms", query, category_filter, include_synonyms, include_related,
                                                     limit)
            if self.cache_search_results:
                cached_results = self.cache_manager.get_search_results(cache_key, "terms")
                if cached_results:
                    self.logger.debug(f"Retrieved term search results from cache: {query}")
                    return cached_results

            self.audit_logger.info("TERM_SEARCH_START", f"Searching terms: {query}", {
                "query": query,
                "category_filter": category_filter,
                "include_synonyms": include_synonyms,
                "include_related": include_related,
                "limit": limit,
                "use_fuzzy": use_fuzzy
            })

            start_time = time.time()

            # Get all terms (with filtering if specified)
            all_terms = self._get_terms_for_search(category_filter)

            # Perform search matching
            matching_terms = []
            query_lower = query.lower().strip()

            for term in all_terms:
                relevance_score = self._calculate_term_relevance(term, query_lower, include_synonyms, include_related)

                if relevance_score > 0:
                    term_result = term.copy()
                    term_result["search_relevance"] = relevance_score
                    term_result["search_query"] = query
                    matching_terms.append(term_result)

            # Apply fuzzy matching if enabled and not many exact matches
            if use_fuzzy and len(matching_terms) < 5:
                fuzzy_matches = self._apply_fuzzy_search_terms(all_terms, query, matching_terms)
                matching_terms.extend(fuzzy_matches)

            # Sort by relevance and limit results
            matching_terms.sort(key=lambda x: x.get("search_relevance", 0), reverse=True)
            limited_results = matching_terms[:limit]

            # Enrich results with additional information
            enriched_results = self._enrich_term_search_results(limited_results)

            # Cache results
            if self.cache_search_results:
                self.cache_manager.set_search_results(cache_key, "terms", enriched_results)

            execution_time = int((time.time() - start_time) * 1000)

            self.audit_logger.info("TERM_SEARCH_SUCCESS", f"Term search completed: {len(enriched_results)} results", {
                "query": query,
                "results_found": len(enriched_results),
                "execution_time_ms": execution_time
            })

            return enriched_results

        except Exception as e:
            self.audit_logger.error("TERM_SEARCH_ERROR", f"Term search failed for query: {query}", {
                "error": str(e)
            })
            raise

    def search_categories(self, query: str, limit: int = None, use_fuzzy: bool = None) -> List[Dict[str, Any]]:
        """
        Search for categories by name or description.

        Args:
            query: Search query string
            limit: Maximum results to return
            use_fuzzy: Whether to use fuzzy matching
        """
        try:
            limit = limit or min(self.default_search_limit, 20)  # Categories typically fewer
            use_fuzzy = use_fuzzy if use_fuzzy is not None else self.enable_fuzzy_search

            # Check cache first
            cache_key = f"categories_{query}_{limit}_{use_fuzzy}"
            if self.cache_search_results:
                cached_results = self.cache_manager.get_search_results(cache_key, "categories")
                if cached_results:
                    self.logger.debug(f"Retrieved category search results from cache: {query}")
                    return cached_results

            self.audit_logger.info("CATEGORY_SEARCH_START", f"Searching categories: {query}", {
                "query": query,
                "limit": limit,
                "use_fuzzy": use_fuzzy
            })

            start_time = time.time()

            # Get all categories
            all_categories = self._get_categories_for_search()

            # Perform search matching
            matching_categories = []
            query_lower = query.lower().strip()

            for category in all_categories:
                relevance_score = self._calculate_category_relevance(category, query_lower)

                if relevance_score > 0:
                    category_result = category.copy()
                    category_result["search_relevance"] = relevance_score
                    category_result["search_query"] = query
                    matching_categories.append(category_result)

            # Apply fuzzy matching if enabled
            if use_fuzzy and len(matching_categories) < 3:
                fuzzy_matches = self._apply_fuzzy_search_categories(all_categories, query, matching_categories)
                matching_categories.extend(fuzzy_matches)

            # Sort and limit
            matching_categories.sort(key=lambda x: x.get("search_relevance", 0), reverse=True)
            limited_results = matching_categories[:limit]

            # Enrich results
            enriched_results = self._enrich_category_search_results(limited_results)

            # Cache results
            if self.cache_search_results:
                self.cache_manager.set_search_results(cache_key, "categories", enriched_results)

            execution_time = int((time.time() - start_time) * 1000)

            self.audit_logger.info("CATEGORY_SEARCH_SUCCESS",
                                   f"Category search completed: {len(enriched_results)} results", {
                                       "query": query,
                                       "results_found": len(enriched_results),
                                       "execution_time_ms": execution_time
                                   })

            return enriched_results

        except Exception as e:
            self.audit_logger.error("CATEGORY_SEARCH_ERROR", f"Category search failed for query: {query}", {
                "error": str(e)
            })
            raise

    def search_all(self, query: str, limit: int = None, sort_by: str = "relevance") -> Dict[str, Any]:
        """
        Search across all business vocabulary (terms and categories).

        Args:
            query: Search query string
            limit: Maximum total results
            sort_by: Sorting method ("relevance", "type", "alphabetical")
        """
        try:
            limit = limit or self.default_search_limit

            # Check cache first
            cache_key = f"all_{query}_{limit}_{sort_by}"
            if self.cache_search_results:
                cached_results = self.cache_manager.get_search_results(cache_key, "all")
                if cached_results:
                    self.logger.debug(f"Retrieved global search results from cache: {query}")
                    return cached_results

            self.audit_logger.info("SEARCH_ALL_START", f"Searching all vocabulary: {query}", {
                "query": query,
                "limit": limit,
                "sort_by": sort_by
            })

            start_time = time.time()

            # Search terms and categories separately
            term_limit = int(limit * 0.7)  # 70% allocation to terms
            category_limit = int(limit * 0.3)  # 30% allocation to categories

            term_results = self.search_terms(query, limit=term_limit)
            category_results = self.search_categories(query, limit=category_limit)

            # Combine results
            all_results = []

            for term in term_results:
                all_results.append({
                    "type": "term",
                    "item": term,
                    "relevance": term.get("search_relevance", 0),
                    "name": term.get("displayName", ""),
                    "description": term.get("description", "")
                })

            for category in category_results:
                all_results.append({
                    "type": "category",
                    "item": category,
                    "relevance": category.get("search_relevance", 0),
                    "name": category.get("displayName", ""),
                    "description": category.get("description", "")
                })

            # Sort results
            all_results = self._sort_search_results(all_results, sort_by)

            # Limit final results
            limited_results = all_results[:limit]

            # Compile response
            result = {
                "query": query,
                "total_results": len(limited_results),
                "term_results": len(term_results),
                "category_results": len(category_results),
                "sort_by": sort_by,
                "results": limited_results,
                "execution_time_ms": int((time.time() - start_time) * 1000),
                "search_metadata": {
                    "fuzzy_matching_enabled": self.enable_fuzzy_search,
                    "semantic_search_enabled": self.enable_semantic_search,
                    "cached_results": False
                }
            }

            # Cache results
            if self.cache_search_results:
                self.cache_manager.set_search_results(cache_key, "all", result)

            self.audit_logger.info("SEARCH_ALL_SUCCESS",
                                   f"Global search completed: {len(limited_results)} total results", {
                                       "query": query,
                                       "term_results": len(term_results),
                                       "category_results": len(category_results),
                                       "execution_time_ms": result["execution_time_ms"]
                                   })

            return result

        except Exception as e:
            self.audit_logger.error("SEARCH_ALL_ERROR", f"Global search failed: {e}")
            raise

    # -------------------------------------------------------------------------
    # Specialized Search Operations
    # -------------------------------------------------------------------------

    def search_by_labels(self, label_filters: Dict[str, str], match_all: bool = True, limit: int = None) -> List[
        Dict[str, Any]]:
        """
        Search for terms by their labels.

        Args:
            label_filters: Dict of label_key: label_value pairs
            match_all: If True, term must have ALL labels; if False, ANY label
            limit: Maximum results
        """
        try:
            limit = limit or self.default_search_limit

            self.audit_logger.info("LABEL_SEARCH_START", "Starting label-based search", {
                "label_filters": label_filters,
                "match_all": match_all,
                "limit": limit
            })

            # Get all terms
            all_terms = self._get_terms_for_search()

            matching_terms = []

            for term in all_terms:
                term_labels = term.get("labels", {})

                if match_all:
                    # All labels must match
                    matches = all(
                        term_labels.get(key) == value
                        for key, value in label_filters.items()
                    )
                else:
                    # Any label must match
                    matches = any(
                        term_labels.get(key) == value
                        for key, value in label_filters.items()
                    )

                if matches:
                    term_result = term.copy()
                    term_result["search_relevance"] = 100  # Exact label matches get high score
                    term_result["match_type"] = "label"
                    term_result["matched_labels"] = {
                        k: v for k, v in label_filters.items()
                        if term_labels.get(k) == v
                    }
                    matching_terms.append(term_result)

            # Sort by relevance and limit
            matching_terms.sort(key=lambda x: x.get("search_relevance", 0), reverse=True)
            limited_results = matching_terms[:limit]

            # Enrich results
            enriched_results = self._enrich_term_search_results(limited_results)

            self.audit_logger.info("LABEL_SEARCH_SUCCESS", f"Label search completed: {len(enriched_results)} results", {
                "label_filters": label_filters,
                "match_all": match_all,
                "results_found": len(enriched_results)
            })

            return enriched_results

        except Exception as e:
            self.audit_logger.error("LABEL_SEARCH_ERROR", "Label search failed", {
                "label_filters": label_filters,
                "error": str(e)
            })
            raise

    def search_terms_by_category(self, category_name: str, include_subcategories: bool = True, limit: int = None) -> \
    List[Dict[str, Any]]:
        """
        Search for all terms within a specific category.

        Args:
            category_name: Name of the category to search in
            include_subcategories: Include terms from child categories
            limit: Maximum results
        """
        try:
            limit = limit or self.default_search_limit

            self.audit_logger.info("CATEGORY_TERM_SEARCH_START", "Starting category-based term search", {
                "category": category_name,
                "include_subcategories": include_subcategories,
                "limit": limit
            })

            # Get terms in the category (this would need TermHandler integration)
            category_terms = self._get_terms_in_category(category_name, include_subcategories)

            # Limit results
            limited_results = category_terms[:limit]

            # Enrich results
            enriched_results = self._enrich_term_search_results(limited_results)

            self.audit_logger.info("CATEGORY_TERM_SEARCH_SUCCESS",
                                   f"Category term search completed: {len(enriched_results)} results", {
                                       "category": category_name,
                                       "results_found": len(enriched_results)
                                   })

            return enriched_results

        except Exception as e:
            self.audit_logger.error("CATEGORY_TERM_SEARCH_ERROR", "Category term search failed", {
                "category": category_name,
                "error": str(e)
            })
            raise

    def get_search_suggestions(self, partial_query: str, suggestion_types: List[str] = None, limit: int = 10) -> Dict[
        str, Any]:
        """
        Get search suggestions for auto-complete functionality.

        Args:
            partial_query: Partial search query
            suggestion_types: Types of suggestions ("terms", "categories", "labels")
            limit: Maximum suggestions per type
        """
        try:
            suggestion_types = suggestion_types or ["terms", "categories"]

            self.audit_logger.info("SEARCH_SUGGESTIONS_START", "Getting search suggestions", {
                "partial_query": partial_query,
                "suggestion_types": suggestion_types,
                "limit": limit
            })

            suggestions = {}
            partial_lower = partial_query.lower()

            # Get term suggestions
            if "terms" in suggestion_types:
                term_suggestions = []
                all_terms = self._get_terms_for_search()

                for term in all_terms:
                    display_name = term.get("displayName", "").lower()
                    if display_name.startswith(partial_lower):
                        term_suggestions.append({
                            "text": term.get("displayName"),
                            "type": "term",
                            "description": term.get("description", "")[:100] + "..." if len(
                                term.get("description", "")) > 100 else term.get("description", ""),
                            "category": self._get_term_category(term)
                        })

                # Sort by name and limit
                term_suggestions.sort(key=lambda x: x["text"])
                suggestions["terms"] = term_suggestions[:limit]

            # Get category suggestions
            if "categories" in suggestion_types:
                category_suggestions = []
                all_categories = self._get_categories_for_search()

                for category in all_categories:
                    display_name = category.get("displayName", "").lower()
                    if display_name.startswith(partial_lower):
                        category_suggestions.append({
                            "text": category.get("displayName"),
                            "type": "category",
                            "description": category.get("description", "")[:100] + "..." if len(
                                category.get("description", "")) > 100 else category.get("description", "")
                        })

                # Sort by name and limit
                category_suggestions.sort(key=lambda x: x["text"])
                suggestions["categories"] = category_suggestions[:limit]

            # Get label suggestions
            if "labels" in suggestion_types:
                label_suggestions = self._get_label_suggestions(partial_query, limit)
                suggestions["labels"] = label_suggestions

            result = {
                "partial_query": partial_query,
                "suggestions": suggestions,
                "total_suggestions": sum(len(sugg) for sugg in suggestions.values())
            }

            self.audit_logger.info("SEARCH_SUGGESTIONS_SUCCESS",
                                   f"Search suggestions completed: {result['total_suggestions']} total", {
                                       "partial_query": partial_query,
                                       "suggestion_types": suggestion_types
                                   })

            return result

        except Exception as e:
            self.audit_logger.error("SEARCH_SUGGESTIONS_ERROR", "Search suggestions failed", {
                "partial_query": partial_query,
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Result Processing and Enrichment
    # -------------------------------------------------------------------------

    def _enrich_term_search_results(self, terms: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enrich term search results with additional information."""
        enriched_results = []

        for term in terms:
            try:
                enriched_term = term.copy()

                # Add search metadata
                enriched_term.update({
                    "result_type": "term",
                    "search_timestamp": datetime.utcnow().isoformat() + "Z"
                })

                # Add relationship summary
                relationships = {
                    "synonyms": term.get("synonyms", []),
                    "related_terms": term.get("relatedTerms", []),
                    "labels": term.get("labels", {}),
                    "category": self._get_term_category(term)
                }
                enriched_term["relationships"] = relationships

                # Add context information
                enriched_term["context"] = {
                    "has_synonyms": len(relationships["synonyms"]) > 0,
                    "has_related_terms": len(relationships["related_terms"]) > 0,
                    "has_labels": len(relationships["labels"]) > 0,
                    "has_category": relationships["category"] is not None
                }

                enriched_results.append(enriched_term)

            except Exception as e:
                self.logger.warning(f"Error enriching term result: {e}")
                enriched_results.append(term)  # Include original if enrichment fails

        return enriched_results

    def _enrich_category_search_results(self, categories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enrich category search results with additional information."""
        enriched_results = []

        for category in categories:
            try:
                enriched_category = category.copy()

                # Add search metadata
                enriched_category.update({
                    "result_type": "category",
                    "search_timestamp": datetime.utcnow().isoformat() + "Z"
                })

                # Add category statistics (would need integration with other handlers)
                enriched_category["statistics"] = {
                    "term_count": 0,  # Placeholder - would be filled by TermHandler
                    "child_categories": 0  # Placeholder - would be filled by CategoryHandler
                }

                enriched_results.append(enriched_category)

            except Exception as e:
                self.logger.warning(f"Error enriching category result: {e}")
                enriched_results.append(category)

        return enriched_results

    def _sort_search_results(self, results: List[Dict[str, Any]], sort_by: str) -> List[Dict[str, Any]]:
        """Sort search results based on specified criteria."""
        try:
            if sort_by == "relevance":
                return sorted(results, key=lambda x: x.get("relevance", 0), reverse=True)

            elif sort_by == "alphabetical":
                return sorted(results, key=lambda x: x.get("name", "").lower())

            elif sort_by == "type":
                # Sort by type, then by relevance within type
                return sorted(results, key=lambda x: (x.get("type", ""), -x.get("relevance", 0)))

            else:
                # Default to relevance
                return sorted(results, key=lambda x: x.get("relevance", 0), reverse=True)

        except Exception as e:
            self.logger.error(f"Error sorting search results: {e}")
            return results

    # -------------------------------------------------------------------------
    # Relevance Calculation and Fuzzy Matching
    # -------------------------------------------------------------------------

    def _calculate_term_relevance(self, term: Dict[str, Any], query_lower: str, include_synonyms: bool,
                                  include_related: bool) -> float:
        """Calculate search relevance score for a term."""
        try:
            score = 0.0

            # Exact match in display name (highest score)
            display_name = term.get("displayName", "").lower()
            if query_lower == display_name:
                score += self.exact_match_boost
            elif query_lower in display_name:
                # Partial match - higher score for matches at beginning
                if display_name.startswith(query_lower):
                    score += 80.0
                else:
                    score += 50.0

            # Match in description
            description = term.get("description", "").lower()
            if query_lower in description:
                # Word boundary matching gets higher score
                if re.search(r'\b' + re.escape(query_lower) + r'\b', description):
                    score += 30.0
                else:
                    score += 15.0

            # Match in synonyms
            if include_synonyms:
                synonyms = term.get("synonyms", [])
                for synonym in synonyms:
                    synonym_lower = synonym.lower()
                    if query_lower == synonym_lower:
                        score += 90.0  # High score for exact synonym match
                        break
                    elif query_lower in synonym_lower:
                        score += 40.0
                        break

            # Match in related terms
            if include_related:
                related_terms = term.get("relatedTerms", [])
                for related in related_terms:
                    related_lower = related.lower()
                    if query_lower == related_lower:
                        score += 70.0
                        break
                    elif query_lower in related_lower:
                        score += 25.0
                        break

            # Match in labels
            labels = term.get("labels", {})
            for key, value in labels.items():
                if query_lower in key.lower() or query_lower in value.lower():
                    score += 10.0
                    break

            return score

        except Exception as e:
            self.logger.warning(f"Error calculating term relevance: {e}")
            return 0.0

    def _calculate_category_relevance(self, category: Dict[str, Any], query_lower: str) -> float:
        """Calculate search relevance score for a category."""
        try:
            score = 0.0

            # Exact match in display name
            display_name = category.get("displayName", "").lower()
            if query_lower == display_name:
                score += self.exact_match_boost
            elif query_lower in display_name:
                if display_name.startswith(query_lower):
                    score += 90.0
                else:
                    score += 60.0

            # Match in description
            description = category.get("description", "").lower()
            if query_lower in description:
                if re.search(r'\b' + re.escape(query_lower) + r'\b', description):
                    score += 40.0
                else:
                    score += 20.0

            return score

        except Exception as e:
            self.logger.warning(f"Error calculating category relevance: {e}")
            return 0.0

    def _apply_fuzzy_search_terms(self, all_terms: List[Dict[str, Any]], query: str,
                                  existing_matches: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Apply fuzzy matching to find additional term matches."""
        if not FUZZY_MATCHING_AVAILABLE:
            return []

        try:
            existing_names = {term.get("displayName", "").lower() for term in existing_matches}
            fuzzy_matches = []

            # Extract term names for fuzzy matching
            term_names = [term.get("displayName", "") for term in all_terms if term.get("displayName")]

            # Find fuzzy matches
            matches = process.extract(query, term_names, scorer=fuzz.partial_ratio, limit=10)

            for match_text, score in matches:
                if score >= self.fuzzy_threshold and match_text.lower() not in existing_names:
                    # Find the original term
                    matching_term = next((term for term in all_terms if term.get("displayName") == match_text), None)
                    if matching_term:
                        fuzzy_result = matching_term.copy()
                        fuzzy_result["search_relevance"] = score * 0.8  # Fuzzy matches get lower score
                        fuzzy_result["match_type"] = "fuzzy"
                        fuzzy_result["fuzzy_score"] = score
                        fuzzy_matches.append(fuzzy_result)

            return fuzzy_matches

        except Exception as e:
            self.logger.warning(f"Error in fuzzy search: {e}")
            return []

    def _apply_fuzzy_search_categories(self, all_categories: List[Dict[str, Any]], query: str,
                                       existing_matches: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Apply fuzzy matching to find additional category matches."""
        if not FUZZY_MATCHING_AVAILABLE:
            return []

        try:
            existing_names = {cat.get("displayName", "").lower() for cat in existing_matches}
            fuzzy_matches = []

            # Extract category names for fuzzy matching
            category_names = [cat.get("displayName", "") for cat in all_categories if cat.get("displayName")]

            # Find fuzzy matches
            matches = process.extract(query, category_names, scorer=fuzz.partial_ratio, limit=5)

            for match_text, score in matches:
                if score >= self.fuzzy_threshold and match_text.lower() not in existing_names:
                    # Find the original category
                    matching_category = next((cat for cat in all_categories if cat.get("displayName") == match_text),
                                             None)
                    if matching_category:
                        fuzzy_result = matching_category.copy()
                        fuzzy_result["search_relevance"] = score * 0.8
                        fuzzy_result["match_type"] = "fuzzy"
                        fuzzy_result["fuzzy_score"] = score
                        fuzzy_matches.append(fuzzy_result)

            return fuzzy_matches

        except Exception as e:
            self.logger.warning(f"Error in fuzzy category search: {e}")
            return []

    # -------------------------------------------------------------------------
    # Data Retrieval Helpers (Integration Points)
    # -------------------------------------------------------------------------

    def _get_terms_for_search(self, category_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get terms for search operations."""
        try:
            # This would integrate with TermHandler
            # For now, return empty list - will be implemented when integrated
            return []

        except Exception as e:
            self.logger.error(f"Error getting terms for search: {e}")
            return []

    def _get_categories_for_search(self) -> List[Dict[str, Any]]:
        """Get categories for search operations."""
        try:
            # This would integrate with CategoryHandler
            # For now, return empty list - will be implemented when integrated
            return []

        except Exception as e:
            self.logger.error(f"Error getting categories for search: {e}")
            return []

    def _get_terms_in_category(self, category_name: str, include_subcategories: bool) -> List[Dict[str, Any]]:
        """Get terms in a specific category."""
        try:
            # This would integrate with TermHandler and CategoryHandler
            # For now, return empty list - will be implemented when integrated
            return []

        except Exception as e:
            self.logger.error(f"Error getting terms in category {category_name}: {e}")
            return []

    def _get_label_suggestions(self, partial_query: str, limit: int) -> List[Dict[str, str]]:
        """Get label key/value suggestions for auto-complete."""
        try:
            # This would analyze all term labels to find suggestions
            # For now, return empty list - will be implemented when integrated
            return []

        except Exception as e:
            self.logger.error(f"Error getting label suggestions: {e}")
            return []

    def _get_term_category(self, term: Dict[str, Any]) -> Optional[str]:
        """Extract category name from term resource path."""
        try:
            resource_name = term.get("name", "")
            if "/categories/" in resource_name:
                parts = resource_name.split("/")
                category_index = parts.index("categories")
                if category_index + 1 < len(parts):
                    return parts[category_index + 1]
            return None
        except Exception:
            return None

    # -------------------------------------------------------------------------
    # Cache Management
    # -------------------------------------------------------------------------

    def _build_search_cache_key(self, search_type: str, query: str, *args) -> str:
        """Build a cache key for search results."""
        # Create a stable cache key from search parameters
        key_parts = [search_type, query.lower().strip()]

        for arg in args:
            if arg is not None:
                key_parts.append(str(arg))

        return "_".join(key_parts)

    def invalidate_search_cache(self):
        """Invalidate all search result caches."""
        try:
            cleared = self.cache_manager.clear(CacheType.SEARCH_RESULTS)
            self.logger.info(f"Invalidated search cache: {cleared} entries cleared")
        except Exception as e:
            self.logger.warning(f"Error invalidating search cache: {e}")

    # -------------------------------------------------------------------------
    # Configuration and Status
    # -------------------------------------------------------------------------

    def get_search_capabilities(self) -> Dict[str, Any]:
        """Get search handler capabilities and configuration."""
        return {
            "status": "healthy",
            "search_types_supported": ["terms", "categories", "all", "labels", "category_terms"],
            "features": {
                "fuzzy_search": {
                    "available": FUZZY_MATCHING_AVAILABLE,
                    "enabled": self.enable_fuzzy_search,
                    "threshold": self.fuzzy_threshold if FUZZY_MATCHING_AVAILABLE else None
                },
                "semantic_search": {
                    "enabled": self.enable_semantic_search
                },
                "result_caching": {
                    "enabled": self.cache_search_results,
                    "ttl_seconds": self.search_cache_ttl
                },
                "auto_complete": True,
                "advanced_filtering": True
            },
            "limits": {
                "default_limit": self.default_search_limit,
                "max_limit": self.max_search_limit,
                "min_query_length": 1,
                "max_suggestions": 10
            },
            "sorting_options": ["relevance", "alphabetical", "type"],
            "suggestion_types": ["terms", "categories", "labels"]
        }

    def get_handler_status(self) -> Dict[str, Any]:
        """Get status of the SearchHandler."""
        try:
            cache_stats = self.cache_manager.get_stats()
            search_cache_count = cache_stats["size_by_type"].get("search_results", 0)

            return {
                "handler": "SearchHandler",
                "capabilities": self.get_search_capabilities(),
                "cache_status": {
                    "search_results_cached": search_cache_count,
                    "cache_enabled": self.cache_search_results
                },
                "performance": {
                    "fuzzy_matching_available": FUZZY_MATCHING_AVAILABLE,
                    "semantic_search_enabled": self.enable_semantic_search
                }
            }

        except Exception as e:
            return {
                "handler": "SearchHandler",
                "error": str(e)
            }