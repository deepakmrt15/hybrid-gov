# glossaryservice/service/glossary_orchestrator.py
"""
Service Orchestration Layer for DiagnosticDATAGovernance Glossary Management.
Coordinates business logic between API layer and specialized manager components.
Handles sync decision logic and workflow coordination only.
FULLY WIRED - ALL MANAGERS ACTIVE
"""

from typing import Dict, Any, Optional, Tuple, List
from datetime import datetime
import traceback

# Import existing reusable components (config passed from API, not reloaded)
from auditloggingservice.audit_logger import AuditLogger
from common.utils.file_parser import (CSVManager, read_csv_from_gcs,
                                      compute_csv_hash, save_last_csv_hash,
                                      get_last_csv_hash)
from common.utils.operation_utils import wait_for_operation

# Import manager components - FULLY WIRED ✅
from .managers.glossary_ops_manager import GlossaryOpsManager
from .managers.search_manager import SearchManager
from .managers.delete_manager import DeleteManager
from .managers.asset_link_manager import AssetLinkManager

# Import service components - FULLY WIRED ✅
from glossaryservice.service.dataplex_glossary_service import DataplexGlossaryService


class GlossaryOrchestrator:
    """
    Main orchestration service for glossary operations.
    Coordinates workflow between specialized manager components.
    Handles sync decision logic and delegates actual work to managers.
    FULLY WIRED - ALL MANAGERS ACTIVE ✅
    """

    def __init__(self, config: Dict[str, Any], logger, audit_logger: AuditLogger):
        """
        Initialize orchestrator with shared configuration and logging.
        Config is loaded once in API and passed down - no reloading here.
        FULLY WIRED INITIALIZATION ✅
        """
        self.config = config
        self.logger = logger
        self.audit_logger = audit_logger

        # Extract key configuration values
        self.project_id = config.get("PROJECT_ID")
        self.gcs_bucket = config.get("GCS_BUCKET_NAME")
        self.csv_file = config.get("GCS_CSV_FILE")
        self.glossary_id = config.get("GLOSSARY_ID")
        self.location = config.get("LOCATION")

        # Initialize Dataplex service FIRST - WIRED ✅
        self.dataplex_service = DataplexGlossaryService(config, logger, audit_logger)

        # Initialize manager components - ALL WIRED ✅
        self.csv_manager = CSVManager(config, logger, audit_logger)
        self.glossary_ops_manager = GlossaryOpsManager(config, logger, audit_logger, self.dataplex_service)
        self.search_manager = SearchManager(config, logger, audit_logger, self.dataplex_service)
        self.delete_manager = DeleteManager(config, logger, audit_logger, self.dataplex_service)
        self.asset_link_manager = AssetLinkManager(config, logger, audit_logger, self.dataplex_service)

        self.logger.info("✅ Glossary Orchestrator FULLY WIRED and initialized successfully")
        self.audit_logger.info("ORCHESTRATOR_INIT", "Glossary orchestrator started with all managers active", {
            "project_id": self.project_id,
            "bucket": self.gcs_bucket,
            "glossary_id": self.glossary_id,
            "managers_active": {
                "csv_manager": True,
                "glossary_ops_manager": True,
                "search_manager": True,
                "delete_manager": True,
                "asset_link_manager": True,
                "dataplex_service": True
            }
        })

    # -------------------------------------------------------------------------
    # Main Sync Orchestration with 5-Case Decision Logic - FULLY WIRED ✅
    # -------------------------------------------------------------------------

    def sync_glossary(self, auth_context: Dict[str, Any], request_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main glossary sync orchestration with comprehensive decision logic.
        Delegates actual work to specialized managers.
        FULLY WIRED - NO MORE PLACEHOLDERS ✅

        Cases:
        1. Same hash + force_run=true → FULL_SYNC
        2. Hash changed + force_run=true → FULL_SYNC
        3. Hash changed + force_run=false → INCREMENTAL_SYNC
        4. Same hash + force_run=false → SKIP_SYNC
        5. No hash exists → INITIAL_SYNC
        """
        try:
            operation = request_data.get("operation", "auto_detect")
            force_run = request_data.get("force_run", False)

            self.audit_logger.info("SYNC_START", "Starting glossary sync orchestration", {
                "principal": auth_context.get("principal"),
                "operation": operation,
                "force_run": force_run
            })

            # Step 1: Get CSV content and compute current hash
            try:
                csv_content = read_csv_from_gcs(self.gcs_bucket, self.csv_file)
                current_hash = compute_csv_hash(csv_content)
                self.logger.info(f"CSV loaded from GCS. Current hash: {current_hash}")
            except Exception as e:
                self.audit_logger.error("CSV_READ_ERROR", "Failed to read CSV from GCS", {"error": str(e)})
                raise ValueError(f"Failed to read CSV file: {e}")

            # Step 2: Get stored hash (returns None if no hash file exists)
            try:
                stored_hash = get_last_csv_hash()
                self.logger.info(f"Stored hash retrieved: {stored_hash}")
            except Exception as e:
                self.logger.warning(f"Could not retrieve stored hash: {e}")
                stored_hash = None

            # Step 3: Determine sync strategy using decision matrix
            sync_strategy = self._determine_sync_strategy(current_hash, stored_hash, force_run)

            self.audit_logger.info("SYNC_STRATEGY", f"Sync strategy determined: {sync_strategy}", {
                "current_hash": current_hash,
                "stored_hash": stored_hash,
                "force_run": force_run,
                "strategy": sync_strategy
            })

            # Step 4: Execute sync based on strategy (delegate to managers) - FULLY WIRED ✅
            result = self._execute_sync_strategy(
                sync_strategy, csv_content, current_hash, stored_hash, auth_context, request_data
            )

            # Step 5: Update stored hash if sync was successful
            if result.get("status") in ["success", "completed"] and sync_strategy != "SKIP_SYNC":
                try:
                    save_last_csv_hash(current_hash)
                    self.logger.info("Hash file updated successfully")
                except Exception as e:
                    self.logger.error(f"Failed to update hash file: {e}")
                    # Don't fail the entire operation for hash update failure

            self.audit_logger.info("SYNC_COMPLETED", "Glossary sync orchestration completed", {
                "strategy": sync_strategy,
                "status": result.get("status"),
                "changes": result.get("changes_made", 0)
            })

            return result

        except Exception as e:
            self.logger.exception("Unexpected error in sync orchestration")
            self.audit_logger.error("SYNC_ORCHESTRATION_ERROR", "Sync orchestration failed", {"error": str(e)})
            raise

    def _determine_sync_strategy(self, current_hash: str, stored_hash: Optional[str], force_run: bool) -> str:
        """
        Determine sync strategy based on hash comparison and force_run flag.
        Returns one of: INITIAL_SYNC, FULL_SYNC, INCREMENTAL_SYNC, SKIP_SYNC
        """
        # Case 5: No previous hash (first run or hash lost)
        if stored_hash is None:
            self.logger.info("No stored hash found - performing initial sync")
            return "INITIAL_SYNC"

        # Case 4: No changes, no force
        elif current_hash == stored_hash and not force_run:
            self.logger.info("No changes detected and force_run=False - skipping sync")
            return "SKIP_SYNC"

        # Case 2: Changes detected, force enabled
        elif current_hash != stored_hash and force_run:
            self.logger.info("Changes detected with force_run=True - performing full sync")
            return "FULL_SYNC"

        # Case 3: Changes detected, no force (incremental)
        elif current_hash != stored_hash and not force_run:
            self.logger.info("Changes detected with force_run=False - performing incremental sync")
            return "INCREMENTAL_SYNC"

        # Case 1: No changes but force enabled
        else:  # current_hash == stored_hash and force_run:
            self.logger.info("No changes but force_run=True - performing full sync")
            return "FULL_SYNC"

    def _execute_sync_strategy(
            self,
            strategy: str,
            csv_content: str,
            current_hash: str,
            stored_hash: Optional[str],
            auth_context: Dict[str, Any],
            request_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Execute the determined sync strategy by delegating to appropriate managers - FULLY WIRED ✅"""

        if strategy == "SKIP_SYNC":
            return {
                "status": "skipped",
                "strategy": strategy,
                "message": "No changes detected - sync skipped",
                "current_hash": current_hash,
                "stored_hash": stored_hash,
                "changes_made": 0
            }

        elif strategy == "INITIAL_SYNC":
            return self._delegate_initial_sync(csv_content, current_hash, auth_context)

        elif strategy == "FULL_SYNC":
            return self._delegate_full_sync(csv_content, current_hash, auth_context)

        elif strategy == "INCREMENTAL_SYNC":
            return self._delegate_incremental_sync(csv_content, current_hash, stored_hash, auth_context)

        else:
            raise ValueError(f"Unknown sync strategy: {strategy}")

    def _delegate_initial_sync(self, csv_content: str, current_hash: str, auth_context: Dict[str, Any]) -> Dict[
        str, Any]:
        """
        Delegate initial sync to managers - FULLY WIRED ✅
        Case 5: No previous hash exists - create everything from scratch.
        """
        try:
            self.audit_logger.info("INITIAL_SYNC_START", "Starting initial sync", {"hash": current_hash})

            # Step 1: Parse CSV content using CSVManager ✅
            parsed_data = self.csv_manager.parse_csv_content(csv_content)

            # Step 2: Validate glossary structure using GlossaryOpsManager ✅
            validation_result = self.glossary_ops_manager.validate_glossary_structure(parsed_data)
            if not validation_result["valid"]:
                self.logger.warning(f"Validation warnings: {validation_result['warnings']}")
                if validation_result["errors"]:
                    raise ValueError(f"Validation errors: {validation_result['errors']}")

            # Step 3: Create all glossary content using GlossaryOpsManager ✅
            creation_result = self.glossary_ops_manager.create_initial_glossary_content(parsed_data, auth_context)

            result = {
                "status": "success",
                "strategy": "INITIAL_SYNC",
                "message": f"Initial sync completed - created {creation_result.get('items_created', 0)} items",
                "current_hash": current_hash,
                "stored_hash": None,
                "changes_made": creation_result.get("items_created", 0),
                "details": creation_result,
                "validation": validation_result
            }

            self.audit_logger.info("INITIAL_SYNC_SUCCESS", "Initial sync completed successfully", result)
            return result

        except Exception as e:
            self.audit_logger.error("INITIAL_SYNC_ERROR", "Initial sync failed", {"error": str(e)})
            raise

    def _delegate_full_sync(self, csv_content: str, current_hash: str, auth_context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Delegate full sync to managers - FULLY WIRED ✅
        Cases 1 & 2: Force run enabled - rebuild everything.
        """
        try:
            self.audit_logger.info("FULL_SYNC_START", "Starting full sync", {"hash": current_hash})

            # Use GlossaryOpsManager orchestrator-compatible wrapper method ✅
            rebuild_result = self.glossary_ops_manager.perform_full_sync(csv_content, auth_context)

            result = {
                "status": "success",
                "strategy": "FULL_SYNC",
                "message": f"Full sync completed - processed {rebuild_result.get('items_created', 0)} items",
                "current_hash": current_hash,
                "changes_made": rebuild_result.get("items_created", 0),
                "details": rebuild_result
            }

            self.audit_logger.info("FULL_SYNC_SUCCESS", "Full sync completed successfully", result)
            return result

        except Exception as e:
            self.audit_logger.error("FULL_SYNC_ERROR", "Full sync failed", {"error": str(e)})
            raise

    def _delegate_incremental_sync(
            self,
            csv_content: str,
            current_hash: str,
            stored_hash: str,
            auth_context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Delegate incremental sync to managers - FULLY WIRED ✅
        Case 3: Changes detected without force run - apply only changes.
        """
        try:
            self.audit_logger.info("INCREMENTAL_SYNC_START", "Starting incremental sync", {
                "current_hash": current_hash,
                "stored_hash": stored_hash
            })

            # Use GlossaryOpsManager orchestrator-compatible wrapper method ✅
            incremental_result = self.glossary_ops_manager.perform_incremental_sync(csv_content, auth_context)

            result = {
                "status": "success",
                "strategy": "INCREMENTAL_SYNC",
                "message": f"Incremental sync completed - applied {incremental_result.get('changes_applied', 0)} changes",
                "current_hash": current_hash,
                "stored_hash": stored_hash,
                "changes_made": incremental_result.get("changes_applied", 0),
                "details": incremental_result
            }

            self.audit_logger.info("INCREMENTAL_SYNC_SUCCESS", "Incremental sync completed successfully", result)
            return result

        except Exception as e:
            self.audit_logger.error("INCREMENTAL_SYNC_ERROR", "Incremental sync failed", {"error": str(e)})
            raise

    # -------------------------------------------------------------------------
    # Delete Operations Orchestration - FULLY WIRED ✅
    # -------------------------------------------------------------------------

    def delete_glossary_item(
            self,
            auth_context: Dict[str, Any],
            delete_type: str,
            item_id: str,
            force_delete: bool = False
    ) -> Dict[str, Any]:
        """
        Orchestrate delete operations - delegate to DeleteManager - FULLY WIRED ✅
        """
        try:
            self.audit_logger.warning("DELETE_ORCHESTRATION_START", f"Starting {delete_type} deletion", {
                "type": delete_type,
                "id": item_id,
                "force": force_delete,
                "principal": auth_context.get("principal")
            })

            # Delegate to DeleteManager - WIRED ✅
            result = self.delete_manager.delete_glossary_item(auth_context, delete_type, item_id, force_delete)

            self.audit_logger.warning("DELETE_SUCCESS", f"{delete_type} deleted successfully", {
                "id": item_id,
                "principal": auth_context.get("principal")
            })

            return result

        except Exception as e:
            self.audit_logger.error("DELETE_ORCHESTRATION_ERROR", "Delete orchestration failed", {"error": str(e)})
            raise

    # -------------------------------------------------------------------------
    # Search Operations Orchestration - FULLY WIRED ✅
    # -------------------------------------------------------------------------

    def search_glossary(
            self,
            auth_context: Dict[str, Any],
            query: str,
            search_type: str = "all",
            limit: int = 50
    ) -> Dict[str, Any]:
        """
        Orchestrate glossary search operations - delegate to SearchManager - FULLY WIRED ✅
        """
        try:
            self.audit_logger.info("SEARCH_ORCHESTRATION_START", "Starting search operation", {
                "query": query,
                "type": search_type,
                "limit": limit,
                "principal": auth_context.get("principal")
            })

            # Delegate to SearchManager - WIRED ✅
            results = self.search_manager.search_glossary(auth_context, query, search_type, limit)

            self.audit_logger.info("SEARCH_SUCCESS", "Search completed successfully", {
                "query": query,
                "results_count": results.get("total_found", 0)
            })

            return results

        except Exception as e:
            self.audit_logger.error("SEARCH_ORCHESTRATION_ERROR", "Search orchestration failed", {"error": str(e)})
            raise

    # -------------------------------------------------------------------------
    # Find Linked Assets Orchestration - FULLY WIRED ✅
    # -------------------------------------------------------------------------

    def find_linked_assets(
            self,
            auth_context: Dict[str, Any],
            term_id: str,
            asset_type: str = "all"
    ) -> Dict[str, Any]:
        """
        Orchestrate finding linked data assets - delegate to AssetLinkManager - FULLY WIRED ✅
        """
        try:
            self.audit_logger.info("FIND_ORCHESTRATION_START", "Starting find linked assets", {
                "term_id": term_id,
                "asset_type": asset_type,
                "principal": auth_context.get("principal")
            })

            # Delegate to AssetLinkManager - WIRED ✅
            linked_assets = self.asset_link_manager.find_linked_assets(auth_context, term_id, asset_type)

            self.audit_logger.info("FIND_SUCCESS", "Find linked assets completed", {
                "term_id": term_id,
                "links_found": linked_assets.get("total_links", 0)
            })

            return linked_assets

        except Exception as e:
            self.audit_logger.error("FIND_ORCHESTRATION_ERROR", "Find assets orchestration failed", {"error": str(e)})
            raise

    # -------------------------------------------------------------------------
    # Health Check and Status - FULLY WIRED ✅
    # -------------------------------------------------------------------------

    def get_orchestrator_health(self) -> Dict[str, Any]:
        """Get orchestrator health status and configuration - FULLY WIRED ✅"""
        try:
            # Get health from all managers
            manager_health = {
                "csv_manager": "active",
                "glossary_ops_manager": self.glossary_ops_manager.get_glossary_ops_health(),
                "search_manager": self.search_manager.get_search_health(),
                "delete_manager": self.delete_manager.get_delete_health(),
                "asset_link_manager": self.asset_link_manager.get_asset_link_health(),
                "dataplex_service": self.dataplex_service.get_service_health()
            }

            # Determine overall status
            overall_status = "healthy"
            for manager, health in manager_health.items():
                if isinstance(health, dict) and health.get("status") != "healthy":
                    overall_status = "degraded"
                    break

            return {
                "status": overall_status,
                "project_id": self.project_id,
                "glossary_id": self.glossary_id,
                "gcs_bucket": self.gcs_bucket,
                "csv_file": self.csv_file,
                "enhanced_features_enabled": self.config.get("ENABLE_ENHANCED_GLOSSARY_FEATURES", "false"),
                "delete_enabled": self.config.get("ENABLE_DELETE_GLOSSARY", "false"),
                "managers": manager_health,
                "integration_status": "fully_wired"
            }

        except Exception as e:
            return {
                "status": "error",
                "error": str(e),
                "integration_status": "wiring_error"
            }

    def get_relationship_preview(self, csv_content: str) -> Dict[str, Any]:
        """
        Preview CSV content analysis - delegate to CSVManager - FULLY WIRED ✅
        Useful for validation without creating anything.
        """
        try:
            # Use CSVManager for analysis ✅
            parsed_data = self.csv_manager.parse_csv_content(csv_content)

            # Use GlossaryOpsManager for validation ✅
            validation_result = self.glossary_ops_manager.validate_glossary_structure(parsed_data)

            return {
                "status": "success",
                "preview": {
                    "total_rows": parsed_data.get("total_rows", 0),
                    "valid_rows": parsed_data.get("valid_rows", 0),
                    "categories_found": len(parsed_data.get("category_data", {})),
                    "validation": validation_result,
                    "sample_terms": [row.get("term") for row in parsed_data.get("parsed_rows", [])[:5]]
                }
            }

        except Exception as e:
            self.audit_logger.error("PREVIEW_ERROR", "CSV preview failed", {"error": str(e)})
            return {
                "status": "error",
                "error": str(e)
            }