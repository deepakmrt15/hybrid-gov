# glossaryservice/service/handlers/term_handler.py
"""
TermHandler - Term CRUD with Synonyms, Related Terms, and Labels

Handles business term management including:
- Term creation, retrieval, updates, and deletion
- Synonyms and related terms management
- Label and metadata management
- Batch operations for performance
- Relationship discovery and validation
- Integration with categories and caching
"""

import time
from typing import Dict, List, Any, Optional, Set, Tuple
from datetime import datetime
from googleapiclient.errors import HttpError

# Import existing reusable components
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger
from common.utils.string_utils import sanitize_id, safe_tensor_to_string

# Import our helper modules
from glossaryservice.service.helpers.dataplex_client_helper import DataplexClientHelper
from glossaryservice.service.utils.cache_manager import CacheManager, CacheType


class TermHandler:
    """
    Handler for term CRUD operations with full relationship management.
    Manages business terms, synonyms, related terms, and labels.
    """

    def __init__(self, client_helper: DataplexClientHelper, cache_manager: CacheManager, logger_inst,
                 audit_logger: AuditLogger):
        """Initialize with client helper, cache manager, and shared logging."""
        self.client_helper = client_helper
        self.cache_manager = cache_manager
        self.logger = logger_inst or setup_logger("term_handler")
        self.audit_logger = audit_logger

        # Configuration
        self.config = client_helper.config
        self.batch_size = int(self.config.get("TERM_BATCH_SIZE", 10))
        self.max_synonyms = int(self.config.get("MAX_SYNONYMS_PER_TERM", 20))
        self.max_related_terms = int(self.config.get("MAX_RELATED_TERMS", 15))

        self.logger.debug("TermHandler initialized")

    # -------------------------------------------------------------------------
    # Individual Term CRUD Operations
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
        """
        Create a business term with relationships.

        Args:
            term_name: Display name for the term
            description: Business definition of the term
            category_name: Optional category to place the term in
            synonyms: Alternative names for the term
            related_terms: Terms related to this term
            labels: Key-value labels for classification
            validate_relationships: Whether to validate synonym/related term references
        """
        try:
            synonyms = synonyms or []
            related_terms = related_terms or []
            labels = labels or {}

            # Validate inputs
            validation_result = self._validate_term_inputs(term_name, description, synonyms, related_terms, labels)
            if not validation_result["valid"]:
                raise ValueError(f"Invalid term data: {validation_result['errors']}")

            self.audit_logger.info("TERM_CREATE_START", f"Creating term: {term_name}", {
                "term": term_name,
                "category": category_name,
                "synonyms_count": len(synonyms),
                "related_terms_count": len(related_terms),
                "labels_count": len(labels)
            })

            # Validate relationships if requested
            if validate_relationships:
                relationship_validation = self._validate_term_relationships(synonyms, related_terms)
                if not relationship_validation["valid"]:
                    self.logger.warning(f"Relationship validation warnings: {relationship_validation['warnings']}")

            # Determine parent (category or glossary)
            parent_resource = self._resolve_term_parent(category_name)

            # Build term
            term_id = sanitize_id(term_name)
            term_body = self._build_term_body(term_name, description, synonyms, related_terms, labels)

            # Create term
            dataplex_service = self.client_helper.get_dataplex_service()

            response = dataplex_service.projects().locations().glossaries().terms().create(
                parent=parent_resource,
                termId=term_id,
                body=term_body
            ).execute()

            # Cache the result
            self.cache_manager.set_term(term_name, response)

            # Cache relationships
            if synonyms or related_terms:
                relationships = self._extract_term_relationships(response)
                self.cache_manager.set_term_relationships(term_name, relationships)

            self.audit_logger.info("TERM_CREATE_SUCCESS", f"Term created: {term_name}", {
                "term_resource": response["name"],
                "category": category_name,
                "term_id": term_id
            })

            return response

        except Exception as e:
            self.audit_logger.error("TERM_CREATE_ERROR", f"Failed to create term {term_name}", {
                "error": str(e)
            })
            raise

    def get_term(self, term_name: str, use_cache: bool = True, include_relationships: bool = True) -> Optional[
        Dict[str, Any]]:
        """
        Get a specific term by name.

        Args:
            term_name: Name of the term to retrieve
            use_cache: Whether to use cached data if available
            include_relationships: Whether to include relationship information
        """
        try:
            # Try cache first if enabled
            if use_cache:
                cached_term = self.cache_manager.get_term(term_name)
                if cached_term:
                    self.logger.debug(f"Retrieved term from cache: {term_name}")

                    if include_relationships:
                        relationships = self.cache_manager.get_term_relationships(term_name)
                        if relationships:
                            cached_term["relationship_info"] = relationships

                    return cached_term

            # Search for term (it might be in a category or directly in glossary)
            term = self._search_term_by_name(term_name)

            if not term:
                self.logger.debug(f"Term not found: {term_name}")
                return None

            # Cache the result
            if use_cache:
                self.cache_manager.set_term(term_name, term)

            # Add relationship information if requested
            if include_relationships:
                relationships = self._extract_term_relationships(term)
                term["relationship_info"] = relationships

                if use_cache:
                    self.cache_manager.set_term_relationships(term_name, relationships)

            self.logger.debug(f"Retrieved term: {term_name}")
            return term

        except Exception as e:
            self.logger.error(f"Error retrieving term {term_name}: {e}")
            raise

    def update_term(
            self,
            term_name: str,
            description: Optional[str] = None,
            synonyms: Optional[List[str]] = None,
            related_terms: Optional[List[str]] = None,
            labels: Optional[Dict[str, str]] = None,
            validate_relationships: bool = True
    ) -> Dict[str, Any]:
        """
        Update an existing term.

        Args:
            term_name: Name of the term to update
            description: New description (None to keep existing)
            synonyms: New synonyms list (None to keep existing)
            related_terms: New related terms list (None to keep existing)
            labels: New labels dict (None to keep existing)
            validate_relationships: Whether to validate relationship references
        """
        try:
            # Get existing term
            existing_term = self.get_term(term_name, use_cache=False, include_relationships=False)
            if not existing_term:
                raise ValueError(f"Term not found: {term_name}")

            self.audit_logger.info("TERM_UPDATE_START", f"Updating term: {term_name}", {
                "updates": {
                    "description": description is not None,
                    "synonyms": synonyms is not None,
                    "related_terms": related_terms is not None,
                    "labels": labels is not None
                }
            })

            # Build update body
            update_body = existing_term.copy()

            if description is not None:
                update_body["description"] = description

            if synonyms is not None:
                # Validate synonyms
                if len(synonyms) > self.max_synonyms:
                    raise ValueError(f"Too many synonyms: {len(synonyms)} > {self.max_synonyms}")

                update_body["synonyms"] = [safe_tensor_to_string(syn) for syn in synonyms]

            if related_terms is not None:
                # Validate related terms
                if len(related_terms) > self.max_related_terms:
                    raise ValueError(f"Too many related terms: {len(related_terms)} > {self.max_related_terms}")

                update_body["relatedTerms"] = [safe_tensor_to_string(rt) for rt in related_terms]

            if labels is not None:
                update_body["labels"] = {k: safe_tensor_to_string(v) for k, v in labels.items()}

            # Validate relationships if requested
            if validate_relationships and (synonyms is not None or related_terms is not None):
                final_synonyms = synonyms if synonyms is not None else existing_term.get("synonyms", [])
                final_related = related_terms if related_terms is not None else existing_term.get("relatedTerms", [])

                relationship_validation = self._validate_term_relationships(final_synonyms, final_related)
                if not relationship_validation["valid"]:
                    self.logger.warning(f"Relationship validation warnings: {relationship_validation['warnings']}")

            # Update term
            dataplex_service = self.client_helper.get_dataplex_service()

            response = dataplex_service.projects().locations().glossaries().terms().patch(
                name=existing_term["name"],
                body=update_body
            ).execute()

            # Invalidate caches
            self.cache_manager.delete(term_name, CacheType.TERMS)
            self.cache_manager.delete(f"{term_name}_relationships", CacheType.RELATIONSHIPS)

            # Cache updated result
            self.cache_manager.set_term(term_name, response)

            # Cache updated relationships
            relationships = self._extract_term_relationships(response)
            self.cache_manager.set_term_relationships(term_name, relationships)

            self.audit_logger.info("TERM_UPDATE_SUCCESS", f"Term updated: {term_name}")

            return response

        except Exception as e:
            self.audit_logger.error("TERM_UPDATE_ERROR", f"Failed to update term {term_name}", {
                "error": str(e)
            })
            raise

    def delete_term(self, term_name: str, check_references: bool = True, force: bool = False) -> Dict[str, Any]:
        """
        Delete a term.

        Args:
            term_name: Name of the term to delete
            check_references: Whether to check for references from other terms
            force: Whether to proceed despite references
        """
        try:
            # Get term to delete
            term = self.get_term(term_name, use_cache=False, include_relationships=False)
            if not term:
                raise ValueError(f"Term not found: {term_name}")

            # Check for references if requested
            if check_references and not force:
                references = self._find_term_references(term_name)
                if references["has_references"]:
                    raise ValueError(
                        f"Term has {references['reference_count']} references: {references['references'][:5]}")

            self.audit_logger.warning("TERM_DELETE_START", f"Deleting term: {term_name}", {
                "term_resource": term["name"],
                "force": force
            })

            # Delete term
            dataplex_service = self.client_helper.get_dataplex_service()

            response = dataplex_service.projects().locations().glossaries().terms().delete(
                name=term["name"]
            ).execute()

            # Clear caches
            self.cache_manager.delete(term_name, CacheType.TERMS)
            self.cache_manager.delete(f"{term_name}_relationships", CacheType.RELATIONSHIPS)

            # Invalidate any search results that might contain this term
            self.cache_manager.clear(CacheType.SEARCH_RESULTS)

            self.audit_logger.warning("TERM_DELETE_SUCCESS", f"Term deleted: {term_name}")

            return response

        except Exception as e:
            self.audit_logger.error("TERM_DELETE_ERROR", f"Failed to delete term {term_name}", {
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Batch Operations
    # -------------------------------------------------------------------------

    def create_terms_batch(self, terms_data: List[Dict[str, Any]], batch_size: int = None, validate_all: bool = True) -> \
    Dict[str, Any]:
        """
        Create multiple terms in batches with proper error handling.

        Args:
            terms_data: List of term data dicts
            batch_size: Size of each batch (None for default)
            validate_all: Whether to validate all terms before starting
        """
        try:
            batch_size = batch_size or self.batch_size
            total_terms = len(terms_data)

            self.audit_logger.info("TERM_BATCH_CREATE_START", f"Creating {total_terms} terms in batches", {
                "total_terms": total_terms,
                "batch_size": batch_size,
                "validate_all": validate_all
            })

            # Validate all terms first if requested
            if validate_all:
                validation_errors = self._validate_terms_batch(terms_data)
                if validation_errors:
                    raise ValueError(f"Batch validation failed: {validation_errors[:5]}")  # Show first 5 errors

            successful_terms = []
            failed_terms = []

            # Process in batches
            for i in range(0, total_terms, batch_size):
                batch = terms_data[i:i + batch_size]
                batch_num = i // batch_size + 1
                total_batches = (total_terms + batch_size - 1) // batch_size

                self.logger.info(
                    f"Processing batch {batch_num}/{total_batches}: terms {i + 1}-{min(i + batch_size, total_terms)}")

                # Process batch
                batch_results = self._process_term_batch(batch)
                successful_terms.extend(batch_results["successful"])
                failed_terms.extend(batch_results["failed"])

                # Rate limiting between batches
                if i + batch_size < total_terms:
                    time.sleep(1)  # 1 second between batches

            # Compile results
            result = {
                "status": "completed",
                "total_terms": total_terms,
                "successful_terms": len(successful_terms),
                "failed_terms": len(failed_terms),
                "success_rate": len(successful_terms) / total_terms * 100,
                "successful_items": successful_terms,
                "failed_items": failed_terms,
                "batch_size": batch_size
            }

            self.audit_logger.info("TERM_BATCH_CREATE_SUCCESS", "Batch term creation completed", {
                "successful": len(successful_terms),
                "failed": len(failed_terms),
                "success_rate": result["success_rate"]
            })

            return result

        except Exception as e:
            self.audit_logger.error("TERM_BATCH_CREATE_ERROR", "Batch term creation failed", {
                "error": str(e)
            })
            raise

    def update_terms_batch(self, updates: List[Dict[str, Any]], batch_size: int = None) -> Dict[str, Any]:
        """
        Update multiple terms in batches.

        Args:
            updates: List of update dicts with 'term_name' and fields to update
            batch_size: Size of each batch
        """
        try:
            batch_size = batch_size or self.batch_size
            total_updates = len(updates)

            self.audit_logger.info("TERM_BATCH_UPDATE_START", f"Updating {total_updates} terms in batches")

            successful_updates = []
            failed_updates = []

            # Process in batches
            for i in range(0, total_updates, batch_size):
                batch = updates[i:i + batch_size]

                for update_data in batch:
                    try:
                        term_name = update_data.pop("term_name")
                        result = self.update_term(term_name, **update_data)

                        successful_updates.append({
                            "term_name": term_name,
                            "resource_name": result["name"],
                            "status": "updated"
                        })

                    except Exception as e:
                        failed_updates.append({
                            "term_name": update_data.get("term_name", "unknown"),
                            "status": "failed",
                            "error": str(e)
                        })

                # Rate limiting
                if i + batch_size < total_updates:
                    time.sleep(0.5)

            result = {
                "status": "completed",
                "total_updates": total_updates,
                "successful_updates": len(successful_updates),
                "failed_updates": len(failed_updates),
                "success_rate": len(successful_updates) / total_updates * 100,
                "successful_items": successful_updates,
                "failed_items": failed_updates
            }

            self.audit_logger.info("TERM_BATCH_UPDATE_SUCCESS", "Batch term update completed", {
                "successful": len(successful_updates),
                "failed": len(failed_updates)
            })

            return result

        except Exception as e:
            self.audit_logger.error("TERM_BATCH_UPDATE_ERROR", "Batch term update failed", {
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Term Discovery and Listing
    # -------------------------------------------------------------------------

    def list_terms(self, category_name: Optional[str] = None, include_relationships: bool = True,
                   use_cache: bool = True) -> List[Dict[str, Any]]:
        """
        List terms, optionally filtered by category.

        Args:
            category_name: Optional category filter
            include_relationships: Whether to include relationship information
            use_cache: Whether to use cached data if available
        """
        try:
            # Determine parent for listing
            if category_name:
                # List terms in specific category
                parent = self._get_category_resource_name(category_name)
            else:
                # List all terms in glossary
                parent = self.client_helper.get_glossary_name()

            # Get from API
            dataplex_service = self.client_helper.get_dataplex_service()

            response = dataplex_service.projects().locations().glossaries().terms().list(
                parent=parent
            ).execute()

            terms = response.get("terms", [])

            # Enrich with relationship information if requested
            if include_relationships:
                for term in terms:
                    term_name = term.get("displayName")
                    if term_name:
                        # Try cache first
                        if use_cache:
                            relationships = self.cache_manager.get_term_relationships(term_name)
                            if not relationships:
                                relationships = self._extract_term_relationships(term)
                                self.cache_manager.set_term_relationships(term_name, relationships)
                        else:
                            relationships = self._extract_term_relationships(term)

                        term["relationship_info"] = relationships

            # Cache individual terms if requested
            if use_cache:
                for term in terms:
                    term_name = term.get("displayName")
                    if term_name:
                        self.cache_manager.set_term(term_name, term)

            self.logger.debug(f"Listed {len(terms)} terms" + (f" in category {category_name}" if category_name else ""))
            return terms

        except Exception as e:
            self.logger.error(f"Error listing terms: {e}")
            raise

    def search_terms_by_pattern(self, pattern: str, search_in: List[str] = None) -> List[Dict[str, Any]]:
        """
        Search terms by pattern in various fields.

        Args:
            pattern: Search pattern
            search_in: Fields to search in ['name', 'description', 'synonyms', 'labels']
        """
        try:
            search_in = search_in or ["name", "description", "synonyms"]

            # Get all terms
            all_terms = self.list_terms(include_relationships=True)

            matching_terms = []
            pattern_lower = pattern.lower()

            for term in all_terms:
                match_score = 0
                match_details = []

                # Search in display name
                if "name" in search_in:
                    display_name = term.get("displayName", "").lower()
                    if pattern_lower in display_name:
                        match_score += 10
                        match_details.append("name")

                # Search in description
                if "description" in search_in:
                    description = term.get("description", "").lower()
                    if pattern_lower in description:
                        match_score += 5
                        match_details.append("description")

                # Search in synonyms
                if "synonyms" in search_in:
                    synonyms = term.get("synonyms", [])
                    for synonym in synonyms:
                        if pattern_lower in synonym.lower():
                            match_score += 8
                            match_details.append("synonyms")
                            break

                # Search in labels
                if "labels" in search_in:
                    labels = term.get("labels", {})
                    for key, value in labels.items():
                        if pattern_lower in key.lower() or pattern_lower in value.lower():
                            match_score += 3
                            match_details.append("labels")
                            break

                if match_score > 0:
                    term["search_match_score"] = match_score
                    term["search_match_details"] = match_details
                    matching_terms.append(term)

            # Sort by match score
            matching_terms.sort(key=lambda x: x.get("search_match_score", 0), reverse=True)

            return matching_terms

        except Exception as e:
            self.logger.error(f"Error searching terms by pattern: {e}")
            raise

    def find_terms_by_labels(self, label_filters: Dict[str, str], match_all: bool = True) -> List[Dict[str, Any]]:
        """
        Find terms matching label criteria.

        Args:
            label_filters: Dict of label_key: label_value pairs to match
            match_all: If True, term must have ALL labels; if False, ANY label
        """
        try:
            all_terms = self.list_terms(include_relationships=True)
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
                    matching_terms.append(term)

            return matching_terms

        except Exception as e:
            self.logger.error(f"Error finding terms by labels: {e}")
            raise

    # -------------------------------------------------------------------------
    # Relationship Management
    # -------------------------------------------------------------------------

    def get_term_relationships(self, term_name: str, use_cache: bool = True) -> Dict[str, Any]:
        """Get detailed relationship information for a term."""
        try:
            # Try cache first
            if use_cache:
                cached_relationships = self.cache_manager.get_term_relationships(term_name)
                if cached_relationships:
                    return cached_relationships

            # Get term data
            term = self.get_term(term_name, use_cache=use_cache, include_relationships=False)
            if not term:
                raise ValueError(f"Term not found: {term_name}")

            # Extract relationships
            relationships = self._extract_term_relationships(term)

            # Add reverse relationships (terms that reference this term)
            reverse_relationships = self._find_reverse_relationships(term_name)
            relationships.update(reverse_relationships)

            # Cache the result
            if use_cache:
                self.cache_manager.set_term_relationships(term_name, relationships)

            return relationships

        except Exception as e:
            self.logger.error(f"Error getting relationships for term {term_name}: {e}")
            raise

    def add_synonym(self, term_name: str, synonym: str) -> Dict[str, Any]:
        """Add a synonym to an existing term."""
        try:
            term = self.get_term(term_name, use_cache=False, include_relationships=False)
            if not term:
                raise ValueError(f"Term not found: {term_name}")

            existing_synonyms = term.get("synonyms", [])

            # Check if synonym already exists
            if synonym in existing_synonyms:
                self.logger.info(f"Synonym '{synonym}' already exists for term '{term_name}'")
                return term

            # Check limits
            if len(existing_synonyms) >= self.max_synonyms:
                raise ValueError(f"Maximum synonyms ({self.max_synonyms}) reached for term '{term_name}'")

            # Add new synonym
            new_synonyms = existing_synonyms + [synonym]

            return self.update_term(term_name, synonyms=new_synonyms)

        except Exception as e:
            self.logger.error(f"Error adding synonym to term {term_name}: {e}")
            raise

    def remove_synonym(self, term_name: str, synonym: str) -> Dict[str, Any]:
        """Remove a synonym from an existing term."""
        try:
            term = self.get_term(term_name, use_cache=False, include_relationships=False)
            if not term:
                raise ValueError(f"Term not found: {term_name}")

            existing_synonyms = term.get("synonyms", [])

            if synonym not in existing_synonyms:
                self.logger.info(f"Synonym '{synonym}' not found for term '{term_name}'")
                return term

            # Remove synonym
            new_synonyms = [s for s in existing_synonyms if s != synonym]

            return self.update_term(term_name, synonyms=new_synonyms)

        except Exception as e:
            self.logger.error(f"Error removing synonym from term {term_name}: {e}")
            raise

    def add_related_term(self, term_name: str, related_term: str, bidirectional: bool = True) -> Dict[str, Any]:
        """
        Add a related term relationship.

        Args:
            term_name: Source term
            related_term: Term to relate to
            bidirectional: If True, also add reverse relationship
        """
        try:
            # Validate that related term exists
            if not self.term_exists(related_term):
                raise ValueError(f"Related term does not exist: {related_term}")

            # Add forward relationship
            term = self.get_term(term_name, use_cache=False, include_relationships=False)
            if not term:
                raise ValueError(f"Term not found: {term_name}")

            existing_related = term.get("relatedTerms", [])

            if related_term not in existing_related:
                if len(existing_related) >= self.max_related_terms:
                    raise ValueError(f"Maximum related terms ({self.max_related_terms}) reached for term '{term_name}'")

                new_related = existing_related + [related_term]
                self.update_term(term_name, related_terms=new_related)

            # Add reverse relationship if requested
            if bidirectional:
                related_term_obj = self.get_term(related_term, use_cache=False, include_relationships=False)
                if related_term_obj:
                    related_existing = related_term_obj.get("relatedTerms", [])
                    if term_name not in related_existing and len(related_existing) < self.max_related_terms:
                        new_related_reverse = related_existing + [term_name]
                        self.update_term(related_term, related_terms=new_related_reverse)

            return self.get_term(term_name, use_cache=False)

        except Exception as e:
            self.logger.error(f"Error adding related term: {e}")
            raise

    # -------------------------------------------------------------------------
    # Validation and Utility Methods
    # -------------------------------------------------------------------------

    def term_exists(self, term_name: str, use_cache: bool = True) -> bool:
        """Check if a term exists."""
        try:
            term = self.get_term(term_name, use_cache=use_cache, include_relationships=False)
            return term is not None
        except Exception:
            return False

    def validate_term_name(self, term_name: str) -> Dict[str, Any]:
        """Validate a term name for creation."""
        validation_result = {
            "term_name": term_name,
            "valid": True,
            "issues": []
        }

        # Check if empty
        if not term_name or not term_name.strip():
            validation_result["valid"] = False
            validation_result["issues"].append("Term name cannot be empty")
            return validation_result

        # Check length
        if len(term_name) > 200:
            validation_result["valid"] = False
            validation_result["issues"].append("Term name too long (max 200 characters)")

        # Check for invalid characters
        sanitized = sanitize_id(term_name)
        if not sanitized:
            validation_result["valid"] = False
            validation_result["issues"].append("Term name contains only invalid characters")

        # Check if already exists
        if self.term_exists(term_name):
            validation_result["valid"] = False
            validation_result["issues"].append("Term already exists")

        return validation_result

    # -------------------------------------------------------------------------
    # Integration Points (for other handlers)
    # -------------------------------------------------------------------------

    def get_term_for_linking(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Get term information specifically for asset linking."""
        try:
            term = self.get_term(term_name, include_relationships=True)
            if not term:
                return None

            return {
                "term_name": term.get("displayName"),
                "term_id": sanitize_id(term_name),
                "resource_name": term.get("name"),
                "description": term.get("description"),
                "category": self._get_term_category(term),
                "synonyms": term.get("synonyms", []),
                "labels": term.get("labels", {}),
                "relationships": term.get("relationship_info", {})
            }

        except Exception as e:
            self.logger.error(f"Error getting term for linking: {e}")
            return None

    def get_terms_for_category(self, category_name: str) -> List[Dict[str, Any]]:
        """Get all terms in a category (for bulk operations)."""
        try:
            return self.list_terms(category_name=category_name, include_relationships=False)
        except Exception as e:
            self.logger.error(f"Error getting terms for category {category_name}: {e}")
            return []

    def get_handler_status(self) -> Dict[str, Any]:
        """Get status of the TermHandler."""
        try:
            # Get some basic stats
            all_terms = self.list_terms(include_relationships=False)

            return {
                "handler": "TermHandler",
                "total_terms": len(all_terms),
                "terms_cached": len([k for k in self.cache_manager._cache.keys() if k.startswith("terms:")]),
                "relationships_cached": len(
                    [k for k in self.cache_manager._cache.keys() if k.startswith("relationships:")]),
                "configuration": {
                    "batch_size": self.batch_size,
                    "max_synonyms": self.max_synonyms,
                    "max_related_terms": self.max_related_terms
                }
            }

        except Exception as e:
            return {
                "handler": "TermHandler",
                "error": str(e)
            }

    # -------------------------------------------------------------------------
    # Private Helper Methods
    # -------------------------------------------------------------------------

    def _validate_term_inputs(self, term_name: str, description: str, synonyms: List[str], related_terms: List[str],
                              labels: Dict[str, str]) -> Dict[str, Any]:
        """Validate term input data."""
        errors = []

        # Validate term name
        name_validation = self.validate_term_name(term_name)
        if not name_validation["valid"]:
            errors.extend(name_validation["issues"])

        # Validate description
        if not description or not description.strip():
            errors.append("Description is required")
        elif len(description) > 2000:
            errors.append("Description too long (max 2000 characters)")

        # Validate synonyms
        if len(synonyms) > self.max_synonyms:
            errors.append(f"Too many synonyms: {len(synonyms)} > {self.max_synonyms}")

        # Validate related terms
        if len(related_terms) > self.max_related_terms:
            errors.append(f"Too many related terms: {len(related_terms)} > {self.max_related_terms}")

        # Validate labels
        if len(labels) > 50:  # Reasonable limit
            errors.append("Too many labels (max 50)")

        return {
            "valid": len(errors) == 0,
            "errors": errors
        }

    def _validate_term_relationships(self, synonyms: List[str], related_terms: List[str]) -> Dict[str, Any]:
        """Validate term relationships."""
        warnings = []

        # Check for duplicate synonyms
        if len(synonyms) != len(set(synonyms)):
            warnings.append("Duplicate synonyms detected")

        # Check for duplicate related terms
        if len(related_terms) != len(set(related_terms)):
            warnings.append("Duplicate related terms detected")

        # Check for overlap between synonyms and related terms
        overlap = set(synonyms) & set(related_terms)
        if overlap:
            warnings.append(f"Overlap between synonyms and related terms: {overlap}")

        return {
            "valid": True,  # These are warnings, not errors
            "warnings": warnings
        }

    def _validate_terms_batch(self, terms_data: List[Dict[str, Any]]) -> List[str]:
        """Validate a batch of terms."""
        errors = []

        term_names = set()
        for i, term_data in enumerate(terms_data):
            term_name = term_data.get("term_name")
            if not term_name:
                errors.append(f"Row {i}: Missing term_name")
                continue

            if term_name in term_names:
                errors.append(f"Row {i}: Duplicate term_name '{term_name}'")

            term_names.add(term_name)

            # Validate individual term
            validation = self._validate_term_inputs(
                term_name,
                term_data.get("description", ""),
                term_data.get("synonyms", []),
                term_data.get("related_terms", []),
                term_data.get("labels", {})
            )

            if not validation["valid"]:
                errors.append(f"Row {i} ({term_name}): {', '.join(validation['errors'])}")

        return errors

    def _process_term_batch(self, batch: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Process a single batch of terms."""
        successful = []
        failed = []

        for term_data in batch:
            try:
                result = self.create_term(
                    term_name=term_data["term_name"],
                    description=term_data["description"],
                    category_name=term_data.get("category_name"),
                    synonyms=term_data.get("synonyms", []),
                    related_terms=term_data.get("related_terms", []),
                    labels=term_data.get("labels", {}),
                    validate_relationships=False  # Skip for batch performance
                )

                successful.append({
                    "term_name": term_data["term_name"],
                    "resource_name": result["name"],
                    "status": "created"
                })

            except Exception as e:
                self.logger.error(f"Failed to create term {term_data['term_name']}: {e}")
                failed.append({
                    "term_name": term_data["term_name"],
                    "status": "failed",
                    "error": str(e)
                })

        return {"successful": successful, "failed": failed}

    def _resolve_term_parent(self, category_name: Optional[str]) -> str:
        """Resolve the parent resource for term creation."""
        if category_name:
            return self._get_category_resource_name(category_name)
        else:
            return self.client_helper.get_glossary_name()

    def _get_category_resource_name(self, category_name: str) -> str:
        """Get the full resource name for a category."""
        category_id = sanitize_id(category_name)
        return self.client_helper.build_category_resource_name(category_id)

    def _build_term_body(self, term_name: str, description: str, synonyms: List[str], related_terms: List[str],
                         labels: Dict[str, str]) -> Dict[str, Any]:
        """Build the term body for API calls."""
        term_body = {
            "displayName": term_name,
            "description": description
        }

        if synonyms:
            term_body["synonyms"] = [safe_tensor_to_string(syn) for syn in synonyms]

        if related_terms:
            term_body["relatedTerms"] = [safe_tensor_to_string(rt) for rt in related_terms]

        if labels:
            term_body["labels"] = {k: safe_tensor_to_string(v) for k, v in labels.items()}

        return term_body

    def _search_term_by_name(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Search for a term by name across categories."""
        try:
            term_id = sanitize_id(term_name)

            # Try direct lookup in glossary first
            try:
                glossary_name = self.client_helper.get_glossary_name()
                term_resource_name = f"{glossary_name}/terms/{term_id}"

                dataplex_service = self.client_helper.get_dataplex_service()

                response = dataplex_service.projects().locations().glossaries().terms().get(
                    name=term_resource_name
                ).execute()

                return response

            except HttpError as he:
                if he.resp.status != 404:
                    raise

            # If not found directly, search in categories
            return self._search_term_in_categories(term_name)

        except Exception as e:
            self.logger.error(f"Error searching for term {term_name}: {e}")
            return None

    def _search_term_in_categories(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Search for a term across all categories."""
        try:
            # This would need CategoryHandler to list categories
            # For now, return None - will be implemented when CategoryHandler is available
            return None

        except Exception as e:
            self.logger.error(f"Error searching term in categories: {e}")
            return None

    def _extract_term_relationships(self, term: Dict[str, Any]) -> Dict[str, Any]:
        """Extract relationship information from a term."""
        return {
            "synonyms": term.get("synonyms", []),
            "related_terms": term.get("relatedTerms", []),
            "labels": term.get("labels", {}),
            "category": self._get_term_category(term)
        }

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

    def _find_term_references(self, term_name: str) -> Dict[str, Any]:
        """Find other terms that reference this term."""
        try:
            # This would search for terms that have this term in their related_terms
            # For now, return empty structure
            return {
                "has_references": False,
                "reference_count": 0,
                "references": []
            }

        except Exception as e:
            self.logger.error(f"Error finding term references: {e}")
            return {"has_references": True, "error": str(e)}

    def _find_reverse_relationships(self, term_name: str) -> Dict[str, Any]:
        """Find terms that reference this term in their relationships."""
        try:
            # This would search across all terms to find reverse relationships
            # For now, return empty structure
            return {
                "referenced_by_synonyms": [],
                "referenced_by_related": []
            }

        except Exception as e:
            self.logger.error(f"Error finding reverse relationships: {e}")
            return {"referenced_by_synonyms": [], "referenced_by_related": []}