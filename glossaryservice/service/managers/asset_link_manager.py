# glossaryservice/service/managers/asset_link_manager.py
"""
AssetLinkManager - Business Logic Layer for Asset-Term Linking Operations.
Handles linking data assets (tables, columns) to glossary terms.
Integrates with Dataplex asset discovery and Data Catalog for comprehensive asset management.
"""

from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
import time

from auditloggingservice.audit_logger import AuditLogger


class AssetLinkManager:
    """
    Business logic manager for asset-term linking operations.
    Manages relationships between data assets and glossary terms.
    """

    def __init__(self, config: Dict[str, Any], logger, audit_logger: AuditLogger, dataplex_service):
        """
        Initialize AssetLinkManager with dependencies.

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

        # Asset linking configuration
        self.project_id = config.get("PROJECT_ID")
        self.location = config.get("LOCATION")
        self.enable_asset_discovery = config.get("ENABLE_ASSET_DISCOVERY", "true").lower() == "true"
        self.max_search_results = int(config.get("MAX_ASSET_SEARCH_RESULTS", 1000))
        self.default_asset_limit = int(config.get("DEFAULT_ASSET_LIMIT", 50))
        self.link_validation_enabled = config.get("ENABLE_LINK_VALIDATION", "true").lower() == "true"

        # Asset type configurations
        self.supported_asset_types = [
            "bigquery.table", "bigquery.dataset", "bigquery.column",
            "cloud_sql.table", "cloud_sql.column",
            "gcs.bucket", "gcs.object",
            "dataplex.asset", "dataplex.entity"
        ]

        self.logger.info("✅ AssetLinkManager initialized successfully")
        self.audit_logger.info("ASSET_LINK_MANAGER_INIT", "Asset Link Manager initialized", {
            "project_id": self.project_id,
            "location": self.location,
            "asset_discovery_enabled": self.enable_asset_discovery,
            "supported_asset_types": len(self.supported_asset_types)
        })

    # -------------------------------------------------------------------------
    # Main Asset Linking Methods (Called by Orchestrator)
    # -------------------------------------------------------------------------

    def find_linked_assets(
            self,
            auth_context: Dict[str, Any],
            term_id: str,
            asset_type: str = "all"
    ) -> Dict[str, Any]:
        """
        Main method to find assets linked to a specific term.
        Called by orchestrator for /find endpoint.
        """
        try:
            start_time = time.time()

            self.audit_logger.info("FIND_ASSETS_START", "Starting linked asset search", {
                "term_id": term_id,
                "asset_type": asset_type,
                "principal": auth_context.get("principal")
            })

            # Validate term exists
            term_info = self._validate_and_get_term(term_id)
            if not term_info:
                raise ValueError(f"Term not found: {term_id}")

            # Search for linked assets
            linked_assets = self._search_linked_assets(term_id, asset_type, term_info)

            # Format results
            execution_time = round((time.time() - start_time) * 1000, 2)
            result = self._format_linked_assets_response(
                term_id, asset_type, linked_assets, execution_time, auth_context
            )

            self.audit_logger.info("FIND_ASSETS_SUCCESS", "Linked asset search completed", {
                "term_id": term_id,
                "assets_found": result["total_links"],
                "execution_time_ms": execution_time,
                "principal": auth_context.get("principal")
            })

            return result

        except Exception as e:
            self.audit_logger.error("FIND_ASSETS_ERROR", "Linked asset search failed", {
                "term_id": term_id,
                "asset_type": asset_type,
                "error": str(e),
                "principal": auth_context.get("principal")
            })
            self.logger.error(f"Find linked assets failed for term {term_id}: {e}")
            raise

    def link_asset_to_term(
            self,
            asset_id: str,
            term_name: str,
            link_type: str = "tagged_with",
            auth_context: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """
        Create a link between an asset and a glossary term.
        """
        try:
            self.audit_logger.info("LINK_ASSET_START", "Starting asset-term link creation", {
                "asset_id": asset_id,
                "term_name": term_name,
                "link_type": link_type,
                "principal": auth_context.get("principal") if auth_context else None
            })

            # Validate term exists
            term_info = self._validate_and_get_term(term_name)
            if not term_info:
                raise ValueError(f"Term not found: {term_name}")

            # Validate asset and link type
            self._validate_asset_link(asset_id, term_name, link_type)

            # Create the link (implementation depends on asset type)
            link_result = self._create_asset_term_link(asset_id, term_name, link_type, term_info)

            self.audit_logger.info("LINK_ASSET_SUCCESS", "Asset-term link created successfully", {
                "asset_id": asset_id,
                "term_name": term_name,
                "link_type": link_type
            })

            return {
                "status": "linked",
                "asset_id": asset_id,
                "term_name": term_name,
                "link_type": link_type,
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "details": link_result
            }

        except Exception as e:
            self.audit_logger.error("LINK_ASSET_ERROR", "Asset-term link creation failed", {
                "asset_id": asset_id,
                "term_name": term_name,
                "error": str(e)
            })
            raise

    def unlink_asset_from_term(
            self,
            asset_id: str,
            term_name: str,
            auth_context: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """
        Remove a link between an asset and a glossary term.
        """
        try:
            self.audit_logger.warning("UNLINK_ASSET_START", "Starting asset-term link removal", {
                "asset_id": asset_id,
                "term_name": term_name,
                "principal": auth_context.get("principal") if auth_context else None
            })

            # Validate term exists
            term_info = self._validate_and_get_term(term_name)
            if not term_info:
                raise ValueError(f"Term not found: {term_name}")

            # Remove the link
            unlink_result = self._remove_asset_term_link(asset_id, term_name, term_info)

            self.audit_logger.warning("UNLINK_ASSET_SUCCESS", "Asset-term link removed successfully", {
                "asset_id": asset_id,
                "term_name": term_name
            })

            return {
                "status": "unlinked",
                "asset_id": asset_id,
                "term_name": term_name,
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "details": unlink_result
            }

        except Exception as e:
            self.audit_logger.error("UNLINK_ASSET_ERROR", "Asset-term link removal failed", {
                "asset_id": asset_id,
                "term_name": term_name,
                "error": str(e)
            })
            raise

    # -------------------------------------------------------------------------
    # Asset Discovery and Search Methods
    # -------------------------------------------------------------------------

    def _search_linked_assets(
            self,
            term_id: str,
            asset_type: str,
            term_info: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Search for assets linked to a term across different asset types.
        """
        try:
            linked_assets = []

            if asset_type == "all" or asset_type == "bigquery":
                # Search BigQuery assets
                bq_assets = self._search_bigquery_assets(term_id, term_info)
                linked_assets.extend(bq_assets)

            if asset_type == "all" or asset_type == "gcs":
                # Search GCS assets
                gcs_assets = self._search_gcs_assets(term_id, term_info)
                linked_assets.extend(gcs_assets)

            if asset_type == "all" or asset_type == "dataplex":
                # Search Dataplex assets
                dataplex_assets = self._search_dataplex_assets(term_id, term_info)
                linked_assets.extend(dataplex_assets)

            if asset_type == "all" or asset_type == "cloud_sql":
                # Search Cloud SQL assets
                sql_assets = self._search_cloud_sql_assets(term_id, term_info)
                linked_assets.extend(sql_assets)

            # Remove duplicates and apply limit
            unique_assets = self._deduplicate_assets(linked_assets)
            return unique_assets[:self.max_search_results]

        except Exception as e:
            self.logger.error(f"Error searching linked assets: {e}")
            return []

    def _search_bigquery_assets(self, term_id: str, term_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search for BigQuery assets linked to the term."""
        try:
            # Placeholder for BigQuery asset discovery
            # This would integrate with BigQuery API and Data Catalog
            assets = []

            # Example implementation structure:
            # 1. Search Data Catalog for entries with term tags
            # 2. Query BigQuery metadata for schema references
            # 3. Look for term name in table/column descriptions

            self.logger.debug(f"Searching BigQuery assets for term: {term_id}")

            # Mock result for now - would be replaced with actual BigQuery discovery
            if self.enable_asset_discovery:
                assets = [
                    {
                        "asset_type": "bigquery.table",
                        "asset_id": f"projects/{self.project_id}/datasets/sample_dataset/tables/sample_table",
                        "name": "sample_table",
                        "description": f"Table tagged with term: {term_id}",
                        "link_type": "tagged_with",
                        "last_updated": datetime.utcnow().isoformat() + "Z"
                    }
                ]

            return assets

        except Exception as e:
            self.logger.error(f"Error searching BigQuery assets: {e}")
            return []

    def _search_gcs_assets(self, term_id: str, term_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search for GCS assets linked to the term."""
        try:
            # Placeholder for GCS asset discovery
            assets = []

            self.logger.debug(f"Searching GCS assets for term: {term_id}")

            # Mock result - would be replaced with actual GCS discovery
            if self.enable_asset_discovery:
                assets = []  # No mock GCS assets for now

            return assets

        except Exception as e:
            self.logger.error(f"Error searching GCS assets: {e}")
            return []

    def _search_dataplex_assets(self, term_id: str, term_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search for Dataplex assets linked to the term."""
        try:
            # Placeholder for Dataplex asset discovery
            assets = []

            self.logger.debug(f"Searching Dataplex assets for term: {term_id}")

            # This would integrate with Dataplex Asset API
            if self.enable_asset_discovery:
                assets = []  # No mock Dataplex assets for now

            return assets

        except Exception as e:
            self.logger.error(f"Error searching Dataplex assets: {e}")
            return []

    def _search_cloud_sql_assets(self, term_id: str, term_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search for Cloud SQL assets linked to the term."""
        try:
            # Placeholder for Cloud SQL asset discovery
            assets = []

            self.logger.debug(f"Searching Cloud SQL assets for term: {term_id}")

            # Mock result - would be replaced with actual Cloud SQL discovery
            if self.enable_asset_discovery:
                assets = []  # No mock SQL assets for now

            return assets

        except Exception as e:
            self.logger.error(f"Error searching Cloud SQL assets: {e}")
            return []

    # -------------------------------------------------------------------------
    # Asset-Term Link Management
    # -------------------------------------------------------------------------

    def _create_asset_term_link(
            self,
            asset_id: str,
            term_name: str,
            link_type: str,
            term_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create the actual link between asset and term.
        Implementation varies by asset type and link mechanism.
        """
        try:
            # Get asset type from asset_id
            asset_type = self._determine_asset_type(asset_id)

            if asset_type.startswith("bigquery"):
                return self._create_bigquery_term_link(asset_id, term_name, link_type, term_info)
            elif asset_type.startswith("gcs"):
                return self._create_gcs_term_link(asset_id, term_name, link_type, term_info)
            elif asset_type.startswith("dataplex"):
                return self._create_dataplex_term_link(asset_id, term_name, link_type, term_info)
            elif asset_type.startswith("cloud_sql"):
                return self._create_sql_term_link(asset_id, term_name, link_type, term_info)
            else:
                raise ValueError(f"Unsupported asset type: {asset_type}")

        except Exception as e:
            self.logger.error(f"Error creating asset-term link: {e}")
            raise

    def _remove_asset_term_link(
            self,
            asset_id: str,
            term_name: str,
            term_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Remove the link between asset and term.
        """
        try:
            # Get asset type from asset_id
            asset_type = self._determine_asset_type(asset_id)

            # Placeholder for link removal logic
            self.logger.debug(f"Removing {asset_type} link for term: {term_name}")

            return {
                "asset_type": asset_type,
                "link_removed": True,
                "method": "placeholder_removal"
            }

        except Exception as e:
            self.logger.error(f"Error removing asset-term link: {e}")
            raise

    # -------------------------------------------------------------------------
    # Asset Type Specific Link Handlers
    # -------------------------------------------------------------------------

    def _create_bigquery_term_link(
            self,
            asset_id: str,
            term_name: str,
            link_type: str,
            term_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Create BigQuery-specific term link (tags, labels, etc.)."""
        # Placeholder for BigQuery-specific linking
        return {
            "asset_type": "bigquery",
            "link_method": "data_catalog_tag",
            "term_resource": term_info.get("name"),
            "status": "linked"
        }

    def _create_gcs_term_link(
            self,
            asset_id: str,
            term_name: str,
            link_type: str,
            term_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Create GCS-specific term link (metadata, labels, etc.)."""
        # Placeholder for GCS-specific linking
        return {
            "asset_type": "gcs",
            "link_method": "object_metadata",
            "term_resource": term_info.get("name"),
            "status": "linked"
        }

    def _create_dataplex_term_link(
            self,
            asset_id: str,
            term_name: str,
            link_type: str,
            term_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Create Dataplex-specific term link (aspects, annotations, etc.)."""
        # Placeholder for Dataplex-specific linking
        return {
            "asset_type": "dataplex",
            "link_method": "asset_aspect",
            "term_resource": term_info.get("name"),
            "status": "linked"
        }

    def _create_sql_term_link(
            self,
            asset_id: str,
            term_name: str,
            link_type: str,
            term_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Create Cloud SQL-specific term link (annotations, etc.)."""
        # Placeholder for Cloud SQL-specific linking
        return {
            "asset_type": "cloud_sql",
            "link_method": "table_annotation",
            "term_resource": term_info.get("name"),
            "status": "linked"
        }

    # -------------------------------------------------------------------------
    # Validation and Utility Methods
    # -------------------------------------------------------------------------

    def _validate_and_get_term(self, term_name: str) -> Optional[Dict[str, Any]]:
        """Validate term exists and return term information."""
        try:
            # Use DataplexGlossaryService integration point
            if self.dataplex_service.validate_term_exists(term_name, use_cache=True):
                return self.dataplex_service.get_term_for_linking(term_name)
            return None
        except Exception as e:
            self.logger.error(f"Error validating term {term_name}: {e}")
            return None

    def validate_asset_link(self, asset_id: str, term_name: str) -> bool:
        """Public method to validate if an asset can be linked to a term."""
        try:
            return self._validate_asset_link(asset_id, term_name, "tagged_with")
        except Exception:
            return False

    def _validate_asset_link(self, asset_id: str, term_name: str, link_type: str) -> bool:
        """Validate that asset and term can be linked."""
        if not self.link_validation_enabled:
            return True

        try:
            # Validate asset ID format
            asset_type = self._determine_asset_type(asset_id)
            if asset_type not in self.supported_asset_types:
                raise ValueError(f"Unsupported asset type: {asset_type}")

            # Validate link type
            valid_link_types = ["tagged_with", "described_by", "governed_by", "categorized_as"]
            if link_type not in valid_link_types:
                raise ValueError(f"Invalid link type: {link_type}")

            return True

        except Exception as e:
            self.logger.error(f"Asset link validation failed: {e}")
            raise

    def _determine_asset_type(self, asset_id: str) -> str:
        """Determine asset type from asset ID."""
        try:
            if "bigquery" in asset_id or "/datasets/" in asset_id:
                if "/tables/" in asset_id:
                    return "bigquery.table"
                return "bigquery.dataset"
            elif "storage.googleapis.com" in asset_id or "/buckets/" in asset_id:
                return "gcs.bucket"
            elif "dataplex" in asset_id or "/lakes/" in asset_id:
                return "dataplex.asset"
            elif "sqladmin" in asset_id or "spanner" in asset_id:
                return "cloud_sql.table"
            else:
                return "unknown"
        except Exception:
            return "unknown"

    def _deduplicate_assets(self, assets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove duplicate assets based on asset_id."""
        seen = set()
        unique_assets = []

        for asset in assets:
            asset_id = asset.get("asset_id")
            if asset_id and asset_id not in seen:
                seen.add(asset_id)
                unique_assets.append(asset)

        return unique_assets

    def _format_linked_assets_response(
            self,
            term_id: str,
            asset_type: str,
            linked_assets: List[Dict[str, Any]],
            execution_time: float,
            auth_context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Format the linked assets response."""
        # Group assets by type
        asset_types_found = list(set(asset.get("asset_type", "unknown") for asset in linked_assets))

        return {
            "status": "success",
            "term_id": term_id,
            "requested_asset_type": asset_type,
            "linked_assets": linked_assets,
            "total_links": len(linked_assets),
            "asset_types_found": asset_types_found,
            "execution_time_ms": execution_time,
            "principal": auth_context.get("principal"),
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "asset_discovery_enabled": self.enable_asset_discovery
        }

    # -------------------------------------------------------------------------
    # Batch Operations and Advanced Features
    # -------------------------------------------------------------------------

    def bulk_link_assets(self, asset_term_mappings: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Link multiple assets to terms in batch."""
        try:
            if len(asset_term_mappings) > 100:  # Reasonable batch limit
                raise ValueError("Batch size too large. Maximum 100 asset-term mappings per batch.")

            self.audit_logger.info("BULK_LINK_START", "Starting bulk asset linking", {
                "mapping_count": len(asset_term_mappings)
            })

            results = {
                "total_requested": len(asset_term_mappings),
                "successful_links": [],
                "failed_links": []
            }

            for mapping in asset_term_mappings:
                try:
                    asset_id = mapping["asset_id"]
                    term_name = mapping["term_name"]
                    link_type = mapping.get("link_type", "tagged_with")

                    link_result = self.link_asset_to_term(asset_id, term_name, link_type)
                    results["successful_links"].append({
                        "asset_id": asset_id,
                        "term_name": term_name,
                        "status": "linked"
                    })
                except Exception as e:
                    results["failed_links"].append({
                        "asset_id": mapping.get("asset_id"),
                        "term_name": mapping.get("term_name"),
                        "error": str(e)
                    })

            results["success_count"] = len(results["successful_links"])
            results["failure_count"] = len(results["failed_links"])

            self.audit_logger.info("BULK_LINK_COMPLETE", "Bulk linking completed", {
                "successful": results["success_count"],
                "failed": results["failure_count"]
            })

            return results

        except Exception as e:
            self.audit_logger.error("BULK_LINK_ERROR", "Bulk linking failed", {"error": str(e)})
            raise

    def get_asset_term_mappings(self, asset_id: str) -> List[Dict[str, Any]]:
        """Get all terms linked to a specific asset."""
        try:
            # Placeholder for reverse lookup
            self.logger.debug(f"Getting term mappings for asset: {asset_id}")

            # This would search across all linking mechanisms to find terms
            # associated with the given asset
            mappings = []  # Placeholder

            return mappings

        except Exception as e:
            self.logger.error(f"Error getting asset term mappings: {e}")
            return []

    # -------------------------------------------------------------------------
    # Health and Status
    # -------------------------------------------------------------------------

    def get_asset_link_health(self) -> Dict[str, Any]:
        """Get asset link manager health status."""
        try:
            # Test basic functionality
            test_term_exists = self.dataplex_service.validate_term_exists("test", use_cache=True)
            service_healthy = True
        except Exception:
            service_healthy = False

        return {
            "status": "healthy" if service_healthy else "degraded",
            "asset_discovery_enabled": self.enable_asset_discovery,
            "link_validation_enabled": self.link_validation_enabled,
            "supported_asset_types": self.supported_asset_types,
            "max_search_results": self.max_search_results,
            "dataplex_service_available": self.dataplex_service is not None,
            "service_integration_healthy": service_healthy
        }