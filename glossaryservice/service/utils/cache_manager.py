# glossaryservice/service/utils/cache_manager.py
"""
CacheManager - Performance Optimization Utility

Provides centralized caching functionality for Dataplex resources to reduce API calls
and improve performance. Handles caching for categories, terms, and their relationships.
"""

import time
import threading
from typing import Dict, List, Any, Optional, Set, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum

# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger


class CacheType(Enum):
    """Types of cached resources."""
    CATEGORIES = "categories"
    TERMS = "terms"
    GLOSSARY = "glossary"
    SEARCH_RESULTS = "search_results"
    RELATIONSHIPS = "relationships"


@dataclass
class CacheEntry:
    """Individual cache entry with metadata."""
    key: str
    data: Any
    cache_type: CacheType
    created_at: datetime
    last_accessed: datetime
    access_count: int = 0
    ttl_seconds: int = 300  # 5 minutes default

    def is_expired(self) -> bool:
        """Check if cache entry has expired."""
        return datetime.utcnow() > self.created_at + timedelta(seconds=self.ttl_seconds)

    def touch(self):
        """Update last accessed time and increment access count."""
        self.last_accessed = datetime.utcnow()
        self.access_count += 1


class CacheManager:
    """
    Centralized cache management for Dataplex resources.
    Thread-safe with configurable TTL and automatic cleanup.
    """

    def __init__(self, logger_inst, audit_logger: AuditLogger, config: Dict[str, Any] = None):
        """Initialize cache manager with configuration."""
        self.logger = logger_inst or setup_logger("cache_manager")
        self.audit_logger = audit_logger
        self.config = config or {}

        # Cache storage - thread-safe
        self._cache: Dict[str, CacheEntry] = {}
        self._lock = threading.RLock()

        # Configuration
        self.default_ttl = int(self.config.get("CACHE_DEFAULT_TTL", 300))  # 5 minutes
        self.max_cache_size = int(self.config.get("CACHE_MAX_SIZE", 1000))
        self.cleanup_interval = int(self.config.get("CACHE_CLEANUP_INTERVAL", 300))  # 5 minutes
        self.enable_stats = self.config.get("CACHE_ENABLE_STATS", "true").lower() == "true"

        # TTL per cache type
        self.ttl_config = {
            CacheType.CATEGORIES: int(self.config.get("CACHE_TTL_CATEGORIES", 600)),  # 10 minutes
            CacheType.TERMS: int(self.config.get("CACHE_TTL_TERMS", 300)),  # 5 minutes
            CacheType.GLOSSARY: int(self.config.get("CACHE_TTL_GLOSSARY", 1800)),  # 30 minutes
            CacheType.SEARCH_RESULTS: int(self.config.get("CACHE_TTL_SEARCH", 120)),  # 2 minutes
            CacheType.RELATIONSHIPS: int(self.config.get("CACHE_TTL_RELATIONSHIPS", 600))  # 10 minutes
        }

        # Statistics
        self.stats = {
            "hits": 0,
            "misses": 0,
            "sets": 0,
            "evictions": 0,
            "cleanups": 0
        }

        # Background cleanup
        self._last_cleanup = time.time()

        self.logger.info("CacheManager initialized with max_size=%d, default_ttl=%d",
                         self.max_cache_size, self.default_ttl)

    # -------------------------------------------------------------------------
    # Core Cache Operations
    # -------------------------------------------------------------------------

    def get(self, key: str, cache_type: CacheType) -> Optional[Any]:
        """Get item from cache."""
        with self._lock:
            cache_key = self._build_cache_key(key, cache_type)

            if cache_key not in self._cache:
                self._record_miss()
                return None

            entry = self._cache[cache_key]

            # Check if expired
            if entry.is_expired():
                self.logger.debug(f"Cache entry expired: {cache_key}")
                del self._cache[cache_key]
                self._record_miss()
                return None

            # Update access info
            entry.touch()
            self._record_hit()

            self.logger.debug(f"Cache hit: {cache_key}")
            return entry.data

    def set(self, key: str, data: Any, cache_type: CacheType, ttl_seconds: Optional[int] = None) -> None:
        """Set item in cache."""
        with self._lock:
            cache_key = self._build_cache_key(key, cache_type)

            # Determine TTL
            if ttl_seconds is None:
                ttl_seconds = self.ttl_config.get(cache_type, self.default_ttl)

            # Create cache entry
            entry = CacheEntry(
                key=cache_key,
                data=data,
                cache_type=cache_type,
                created_at=datetime.utcnow(),
                last_accessed=datetime.utcnow(),
                ttl_seconds=ttl_seconds
            )

            # Check if we need to evict items
            if len(self._cache) >= self.max_cache_size:
                self._evict_lru_items()

            self._cache[cache_key] = entry
            self._record_set()

            self.logger.debug(f"Cache set: {cache_key} (TTL: {ttl_seconds}s)")

    def delete(self, key: str, cache_type: CacheType) -> bool:
        """Delete specific item from cache."""
        with self._lock:
            cache_key = self._build_cache_key(key, cache_type)

            if cache_key in self._cache:
                del self._cache[cache_key]
                self.logger.debug(f"Cache delete: {cache_key}")
                return True

            return False

    def clear(self, cache_type: Optional[CacheType] = None) -> int:
        """Clear cache entries, optionally filtered by type."""
        with self._lock:
            if cache_type is None:
                # Clear all
                count = len(self._cache)
                self._cache.clear()
                self.logger.info(f"Cleared entire cache: {count} entries")
            else:
                # Clear specific type
                keys_to_delete = [
                    key for key, entry in self._cache.items()
                    if entry.cache_type == cache_type
                ]

                for key in keys_to_delete:
                    del self._cache[key]

                count = len(keys_to_delete)
                self.logger.info(f"Cleared {cache_type.value} cache: {count} entries")

            return count

    def exists(self, key: str, cache_type: CacheType) -> bool:
        """Check if key exists in cache (without accessing it)."""
        with self._lock:
            cache_key = self._build_cache_key(key, cache_type)

            if cache_key not in self._cache:
                return False

            entry = self._cache[cache_key]
            return not entry.is_expired()

    # -------------------------------------------------------------------------
    # Specialized Cache Operations for Dataplex Resources
    # -------------------------------------------------------------------------

    def get_category(self, category_name: str) -> Optional[Dict[str, Any]]:
        """Get cached category by name."""
        return self.get(category_name, CacheType.CATEGORIES)

    def set_category(self, category_name: str, category_data: Dict[str, Any]) -> None:
        """Cache category data."""
        self.set(category_name, category_data, CacheType.CATEGORIES)

    def get_term(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Get cached term by name."""
        return self.get(term_name, CacheType.TERMS)

    def set_term(self, term_name: str, term_data: Dict[str, Any]) -> None:
        """Cache term data."""
        self.set(term_name, term_data, CacheType.TERMS)

    def get_glossary(self) -> Optional[Dict[str, Any]]:
        """Get cached glossary data."""
        return self.get("main_glossary", CacheType.GLOSSARY)

    def set_glossary(self, glossary_data: Dict[str, Any]) -> None:
        """Cache glossary data."""
        self.set("main_glossary", glossary_data, CacheType.GLOSSARY)

    def get_search_results(self, query: str, search_type: str) -> Optional[List[Dict[str, Any]]]:
        """Get cached search results."""
        search_key = f"{query}_{search_type}"
        return self.get(search_key, CacheType.SEARCH_RESULTS)

    def set_search_results(self, query: str, search_type: str, results: List[Dict[str, Any]]) -> None:
        """Cache search results."""
        search_key = f"{query}_{search_type}"
        self.set(search_key, results, CacheType.SEARCH_RESULTS)

    def get_term_relationships(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Get cached term relationships."""
        return self.get(f"{term_name}_relationships", CacheType.RELATIONSHIPS)

    def set_term_relationships(self, term_name: str, relationships: Dict[str, Any]) -> None:
        """Cache term relationships."""
        self.set(f"{term_name}_relationships", relationships, CacheType.RELATIONSHIPS)

    # -------------------------------------------------------------------------
    # Bulk Operations
    # -------------------------------------------------------------------------

    def set_categories_bulk(self, categories: Dict[str, Dict[str, Any]]) -> None:
        """Set multiple categories in cache."""
        with self._lock:
            for category_name, category_data in categories.items():
                self.set_category(category_name, category_data)

        self.logger.info(f"Bulk cached {len(categories)} categories")

    def set_terms_bulk(self, terms: Dict[str, Dict[str, Any]]) -> None:
        """Set multiple terms in cache."""
        with self._lock:
            for term_name, term_data in terms.items():
                self.set_term(term_name, term_data)

        self.logger.info(f"Bulk cached {len(terms)} terms")

    def invalidate_category_tree(self, root_category: str) -> int:
        """Invalidate a category and all its child categories."""
        with self._lock:
            # This would need to know the category hierarchy
            # For now, just invalidate the specific category
            invalidated = 0

            if self.delete(root_category, CacheType.CATEGORIES):
                invalidated += 1

            # Also invalidate any related search results and relationships
            self._invalidate_related_caches(root_category)

            return invalidated

    def refresh_category_cache(self, categories: List[Dict[str, Any]]) -> None:
        """Refresh category cache with fresh data."""
        # Clear existing category cache
        cleared = self.clear(CacheType.CATEGORIES)

        # Set new data
        for category in categories:
            category_name = category.get("displayName")
            if category_name:
                self.set_category(category_name, category)

        self.logger.info(f"Refreshed category cache: cleared {cleared}, set {len(categories)}")

    def refresh_term_cache(self, terms: List[Dict[str, Any]]) -> None:
        """Refresh term cache with fresh data."""
        # Clear existing term cache
        cleared = self.clear(CacheType.TERMS)

        # Set new data
        for term in terms:
            term_name = term.get("displayName")
            if term_name:
                self.set_term(term_name, term)

        self.logger.info(f"Refreshed term cache: cleared {cleared}, set {len(terms)}")

    # -------------------------------------------------------------------------
    # Cache Maintenance and Cleanup
    # -------------------------------------------------------------------------

    def cleanup_expired(self) -> int:
        """Remove expired entries from cache."""
        with self._lock:
            current_time = datetime.utcnow()
            expired_keys = [
                key for key, entry in self._cache.items()
                if entry.is_expired()
            ]

            for key in expired_keys:
                del self._cache[key]

            if expired_keys:
                self.logger.debug(f"Cleaned up {len(expired_keys)} expired cache entries")

            self._last_cleanup = time.time()
            self.stats["cleanups"] += 1

            return len(expired_keys)

    def _evict_lru_items(self, count: int = None) -> int:
        """Evict least recently used items."""
        if count is None:
            count = max(1, int(self.max_cache_size * 0.1))  # Evict 10% by default

        # Sort by last accessed time
        sorted_entries = sorted(
            self._cache.items(),
            key=lambda x: x[1].last_accessed
        )

        evicted = 0
        for key, entry in sorted_entries[:count]:
            del self._cache[key]
            evicted += 1
            self.stats["evictions"] += 1

        if evicted > 0:
            self.logger.debug(f"Evicted {evicted} LRU cache entries")

        return evicted

    def auto_cleanup(self) -> None:
        """Perform automatic cleanup if needed."""
        current_time = time.time()

        if current_time - self._last_cleanup > self.cleanup_interval:
            expired = self.cleanup_expired()

            # If cache is still too full, evict some LRU items
            if len(self._cache) > self.max_cache_size * 0.9:  # 90% threshold
                self._evict_lru_items()

    # -------------------------------------------------------------------------
    # Statistics and Monitoring
    # -------------------------------------------------------------------------

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        with self._lock:
            total_requests = self.stats["hits"] + self.stats["misses"]
            hit_rate = (self.stats["hits"] / max(total_requests, 1)) * 100

            # Calculate cache size by type
            size_by_type = {}
            for cache_type in CacheType:
                size_by_type[cache_type.value] = sum(
                    1 for entry in self._cache.values()
                    if entry.cache_type == cache_type
                )

            return {
                "total_entries": len(self._cache),
                "max_size": self.max_cache_size,
                "utilization_percent": (len(self._cache) / max(self.max_cache_size, 1)) * 100,
                "hit_rate_percent": hit_rate,
                "requests": {
                    "hits": self.stats["hits"],
                    "misses": self.stats["misses"],
                    "total": total_requests
                },
                "operations": {
                    "sets": self.stats["sets"],
                    "evictions": self.stats["evictions"],
                    "cleanups": self.stats["cleanups"]
                },
                "size_by_type": size_by_type,
                "last_cleanup": self._last_cleanup
            }

    def get_cache_health(self) -> Dict[str, Any]:
        """Get cache health status."""
        stats = self.get_stats()

        health_status = "healthy"
        issues = []

        # Check utilization
        if stats["utilization_percent"] > 90:
            health_status = "warning"
            issues.append("Cache utilization high (>90%)")

        # Check hit rate
        if stats["hit_rate_percent"] < 50:
            health_status = "warning"
            issues.append("Cache hit rate low (<50%)")

        # Check if cleanup is needed
        if time.time() - self._last_cleanup > self.cleanup_interval * 2:
            health_status = "warning"
            issues.append("Cache cleanup overdue")

        return {
            "status": health_status,
            "issues": issues,
            "stats": stats,
            "configuration": {
                "max_size": self.max_cache_size,
                "default_ttl": self.default_ttl,
                "cleanup_interval": self.cleanup_interval
            }
        }

    # -------------------------------------------------------------------------
    # Private Helper Methods
    # -------------------------------------------------------------------------

    def _build_cache_key(self, key: str, cache_type: CacheType) -> str:
        """Build a cache key with type prefix."""
        return f"{cache_type.value}:{key}"

    def _record_hit(self):
        """Record cache hit."""
        if self.enable_stats:
            self.stats["hits"] += 1

    def _record_miss(self):
        """Record cache miss."""
        if self.enable_stats:
            self.stats["misses"] += 1

    def _record_set(self):
        """Record cache set operation."""
        if self.enable_stats:
            self.stats["sets"] += 1

    def _invalidate_related_caches(self, resource_name: str):
        """Invalidate caches related to a specific resource."""
        with self._lock:
            # Invalidate search results that might contain this resource
            search_keys_to_delete = [
                key for key, entry in self._cache.items()
                if entry.cache_type == CacheType.SEARCH_RESULTS
            ]

            for key in search_keys_to_delete:
                del self._cache[key]

            # Invalidate relationships that mention this resource
            relationship_keys_to_delete = [
                key for key, entry in self._cache.items()
                if entry.cache_type == CacheType.RELATIONSHIPS and resource_name in str(entry.data)
            ]

            for key in relationship_keys_to_delete:
                del self._cache[key]

    # -------------------------------------------------------------------------
    # Context Manager Support
    # -------------------------------------------------------------------------

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - perform cleanup."""
        self.cleanup_expired()

    def __len__(self) -> int:
        """Return cache size."""
        return len(self._cache)

    def __str__(self) -> str:
        """String representation for debugging."""
        stats = self.get_stats()
        return f"CacheManager(entries={stats['total_entries']}, hit_rate={stats['hit_rate_percent']:.1f}%)"