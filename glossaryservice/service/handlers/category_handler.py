# glossaryservice/service/helpers/category_handler.py
"""
Enhanced CategoryHandler - Category Management with Hierarchy Support

KEEPS all existing utility functions AND adds CategoryHandler class.
This maintains your existing code while adding the orchestration layer.
"""

import time
from typing import Dict, List, Optional, Set, Any
from googleapiclient.errors import HttpError

# Import existing reusable components
from common.utils.string_utils import sanitize_id
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger

# Keep existing constants and exceptions
audit_logger = AuditLogger("glossary-agent")
MAX_CATEGORY_DEPTH = 3


class CategoryHierarchyError(Exception):
    pass


# ========================================================================
# EXISTING UTILITY FUNCTIONS (PRESERVED EXACTLY AS-IS)
# ========================================================================

def build_category_graph(rows: List[Dict[str, str]]) -> Dict[str, Optional[str]]:
    """
    Build a mapping of category -> parent_category from CSV rows.
    Assumes 'category' and 'parent_category' columns exist.
    """
    graph = {}
    for row in rows:
        cat = (row.get("category") or "").strip()
        parent = (row.get("parent_category") or "").strip() or None
        if cat:
            graph[cat] = parent
    return graph


def validate_category_hierarchy(graph: Dict[str, Optional[str]]):
    """
    Validates category hierarchy for cycles and max depth.
    Raises CategoryHierarchyError if invalid.
    """

    def get_depth(cat: str, visited: Set[str]) -> int:
        if cat not in graph or graph[cat] is None:
            return 1
        if cat in visited:
            raise CategoryHierarchyError(f"Cycle detected at category '{cat}'")
        visited.add(cat)
        depth = 1 + get_depth(graph[cat], visited)
        visited.remove(cat)
        return depth

    for category in graph.keys():
        depth = get_depth(category, set())
        if depth > MAX_CATEGORY_DEPTH:
            raise CategoryHierarchyError(f"Category '{category}' exceeds max depth of {MAX_CATEGORY_DEPTH}")


def order_categories_for_creation(graph: Dict[str, Optional[str]]) -> List[str]:
    """
    Returns list of categories ordered so parents come before children.
    """
    ordered = []
    visited = set()

    def visit(cat: str):
        if cat in visited:
            return
        parent = graph.get(cat)
        if parent:
            visit(parent)
        visited.add(cat)
        ordered.append(cat)

    for cat in graph.keys():
        visit(cat)
    return ordered


def detect_cycle(categories_graph):
    """Detect cycle in category graph."""
    visited = set()
    stack = set()

    def visit(node):
        if node in stack:
            return True
        if node in visited:
            return False
        visited.add(node)
        stack.add(node)
        parent = categories_graph.get(node)
        if parent and visit(parent):
            return True
        stack.remove(node)
        return False

    for node in categories_graph:
        if visit(node):
            raise ValueError(f"Cycle detected involving category '{node}'")


def create_category_with_parent(
        service,
        glossary_name: str,
        category: str,
        parent_category: Optional[str],
        existing_categories: Dict[str, str],
        logger,
        dry_run: bool = False,
) -> str:
    """
    Creates a category with optional parent.
    Returns the created category resource name.
    Uses existing_categories mapping: {category_name -> resource_name}.
    """
    if category in existing_categories:
        return existing_categories[category]

    # Determine parent resource
    parent_resource = glossary_name
    if parent_category:
        parent_resource = existing_categories.get(parent_category)
        if not parent_resource:
            raise ValueError(
                f"Parent category '{parent_category}' must exist before creating '{category}'."
            )

    category_id = sanitize_id(category)

    if dry_run:
        logger.info(f"[DRY-RUN] Would create category '{category}' under '{parent_resource}'")
        return f"dry-run/{category_id}"

    body = {"displayName": category, "description": f"Category {category}"}
    logger.debug(
        f"DEBUG creating category '{category}' with parent_resource='{parent_resource}', category_id='{category_id}', body={body}")
    time.sleep(10)

    try:
        resp = (
            service.projects()
            .locations()
            .glossaries()
            .categories()
            .create(parent=parent_resource, categoryId=category_id, body=body)
            .execute()
        )
        resource_name = resp["name"]
        existing_categories[category] = resource_name
        logger.info(f"Category created: {resource_name}")
        return resource_name
    except HttpError as he:
        logger.error(f"Failed to create category '{category}': {he}", exc_info=True)
        raise


# ========================================================================
# NEW CATEGORYHANDLER CLASS (ORCHESTRATION LAYER)
# ========================================================================

class CategoryHandler:
    """
    Enhanced category management that builds on existing utility functions.
    Provides high-level CRUD operations and orchestrates the existing hierarchy logic.
    """

    def __init__(self, client_helper, logger_inst, audit_logger: AuditLogger):
        """Initialize with client helper and shared logging."""
        self.client_helper = client_helper
        self.logger = logger_inst or setup_logger("category_handler")
        self.audit_logger = audit_logger

        # Category cache for performance
        self._existing_categories = {}
        self._cache_timestamp = None
        self._cache_ttl = 300  # 5 minutes

        self.logger.debug("CategoryHandler initialized")

    # -------------------------------------------------------------------------
    # High-Level Category Hierarchy Operations (Uses Existing Functions)
    # -------------------------------------------------------------------------

    def create_categories_from_csv_rows(self, csv_rows: List[Dict[str, str]], dry_run: bool = False) -> Dict[str, Any]:
        """
        Create category hierarchy from CSV rows using existing utility functions.

        This method orchestrates the existing functions:
        1. build_category_graph() - Parse CSV into hierarchy
        2. validate_category_hierarchy() - Check for cycles/depth
        3. order_categories_for_creation() - Sort for dependency order
        4. create_category_with_parent() - Create each category
        """
        try:
            self.audit_logger.info("CATEGORY_HIERARCHY_CREATE_START", "Creating category hierarchy from CSV", {
                "total_rows": len(csv_rows),
                "dry_run": dry_run
            })

            # Step 1: Use existing build_category_graph() to parse CSV
            self.logger.info("Building category graph from CSV rows...")
            category_hierarchy = build_category_graph(csv_rows)

            self.logger.info(f"Category hierarchy extracted: {len(category_hierarchy)} categories")

            # Step 2: Use existing validate_category_hierarchy() to check for issues
            self.logger.info("Validating category hierarchy...")
            try:
                validate_category_hierarchy(category_hierarchy)
                self.logger.info("✅ Category hierarchy validation passed")
            except CategoryHierarchyError as e:
                self.audit_logger.error("CATEGORY_HIERARCHY_INVALID", "Category hierarchy validation failed", {
                    "error": str(e)
                })
                raise ValueError(f"Invalid category hierarchy: {e}")

            # Step 3: Use existing order_categories_for_creation() to get creation order
            self.logger.info("Determining category creation order...")
            ordered_categories = order_categories_for_creation(category_hierarchy)

            self.logger.info(f"Category creation order: {ordered_categories}")

            # Step 4: Create categories using existing create_category_with_parent()
            return self._execute_category_creation(category_hierarchy, ordered_categories, dry_run)

        except Exception as e:
            self.audit_logger.error("CATEGORY_HIERARCHY_CREATE_ERROR", "Category hierarchy creation failed", {
                "error": str(e)
            })
            raise

    def create_categories_from_hierarchy_dict(self, category_hierarchy: Dict[str, Optional[str]],
                                              dry_run: bool = False) -> Dict[str, Any]:
        """Create categories from a pre-built hierarchy dictionary."""
        try:
            # Step 1: Validate the provided hierarchy using existing function
            validate_category_hierarchy(category_hierarchy)

            # Step 2: Order categories for creation using existing function
            ordered_categories = order_categories_for_creation(category_hierarchy)

            # Step 3: Execute creation
            return self._execute_category_creation(category_hierarchy, ordered_categories, dry_run)

        except Exception as e:
            self.audit_logger.error("CATEGORY_HIERARCHY_DICT_CREATE_ERROR",
                                    "Category hierarchy creation from dict failed", {
                                        "error": str(e)
                                    })
            raise

    def _execute_category_creation(self, category_hierarchy: Dict[str, Optional[str]], ordered_categories: List[str],
                                   dry_run: bool) -> Dict[str, Any]:
        """Execute the actual category creation using existing create_category_with_parent()."""
        try:
            # Ensure we have the latest category cache
            if not dry_run:
                self._refresh_category_cache()

            # Get Dataplex service and glossary name
            dataplex_service = self.client_helper.get_dataplex_service()
            glossary_name = self.client_helper.get_glossary_name()

            created_categories = {}
            creation_results = []

            self.logger.info(f"Creating {len(ordered_categories)} categories...")

            for category_name in ordered_categories:
                try:
                    parent_category = category_hierarchy.get(category_name)

                    # Use existing create_category_with_parent() function
                    category_resource = create_category_with_parent(
                        service=dataplex_service,
                        glossary_name=glossary_name,
                        category=category_name,
                        parent_category=parent_category,
                        existing_categories=self._existing_categories,
                        logger=self.logger,
                        dry_run=dry_run
                    )

                    created_categories[category_name] = category_resource
                    creation_results.append({
                        "category": category_name,
                        "parent": parent_category,
                        "resource_name": category_resource,
                        "status": "created" if not dry_run else "validated"
                    })

                except Exception as e:
                    self.logger.error(f"Failed to create category {category_name}: {e}")
                    creation_results.append({
                        "category": category_name,
                        "parent": category_hierarchy.get(category_name),
                        "status": "failed",
                        "error": str(e)
                    })

            # Compile results
            result = {
                "status": "completed",
                "dry_run": dry_run,
                "total_categories": len(category_hierarchy),
                "successful_categories": len(created_categories),
                "failed_categories": len(category_hierarchy) - len(created_categories),
                "creation_order": ordered_categories,
                "results": creation_results,
                "created_resources": created_categories
            }

            return result

        except Exception as e:
            self.audit_logger.error("CATEGORY_CREATION_EXECUTION_ERROR", "Category creation execution failed", {
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Individual Category CRUD Operations
    # -------------------------------------------------------------------------

    def get_category(self, category_name: str) -> Optional[Dict[str, Any]]:
        """Get a specific category by name."""
        try:
            category_id = sanitize_id(category_name)
            category_resource_name = self.client_helper.build_category_resource_name(category_id)

            dataplex_service = self.client_helper.get_dataplex_service()

            response = dataplex_service.projects().locations().glossaries().categories().get(
                name=category_resource_name
            ).execute()

            return response

        except HttpError as he:
            if he.resp.status == 404:
                return None
            else:
                self.logger.error(f"Error retrieving category {category_name}: {he}")
                raise

    def list_categories(self, include_hierarchy: bool = True) -> List[Dict[str, Any]]:
        """List all categories in the glossary."""
        try:
            dataplex_service = self.client_helper.get_dataplex_service()
            glossary_name = self.client_helper.get_glossary_name()

            response = dataplex_service.projects().locations().glossaries().categories().list(
                parent=glossary_name
            ).execute()

            categories = response.get("categories", [])
            return categories

        except Exception as e:
            self.logger.error(f"Error listing categories: {e}")
            raise

    def _refresh_category_cache(self):
        """Refresh the cache of existing categories."""
        try:
            categories = self.list_categories(include_hierarchy=False)
            self._existing_categories = {}

            for category in categories:
                display_name = category.get("displayName")
                if display_name:
                    self._existing_categories[display_name] = category.get("name")

            self._cache_timestamp = time.time()
            self.logger.debug(f"Refreshed category cache: {len(self._existing_categories)} categories")

        except Exception as e:
            self.logger.warning(f"Failed to refresh category cache: {e}")

    def get_handler_status(self) -> Dict[str, Any]:
        """Get status of the CategoryHandler."""
        return {
            "handler": "CategoryHandler",
            "cache_status": {
                "categories_cached": len(self._existing_categories),
                "cache_fresh": time.time() - (self._cache_timestamp or 0) < self._cache_ttl
            }
        }