# common.util.file_parser.py

import hashlib
import csv
from io import StringIO
from typing import Optional, Dict, Tuple, List, Any
from google.cloud import storage
from google.api_core.exceptions import GoogleAPIError
from common.config.common_config import load_and_validate_config
from common.config.logging_config import setup_logger
from  auditloggingservice.audit_logger import AuditLogger

audit_logger = AuditLogger("glossary-agent")  # instantiated once for this service
# Load configuration and logger
config = load_and_validate_config()
logger = setup_logger("data_loader_utils")

PROJECT_ID = config["PROJECT_ID"]
GCS_BUCKET_NAME = config["GCS_BUCKET_NAME"]
HASH_FILE = config.get("HASH_FILE", "glossary_sync_hash.txt")


#--------------------------------------------------------------------
# load csv from bucket
#--------------------------------------------------------------------
def read_csv_from_gcs(bucket_name: str, file_name: str) -> str:
    """
    Reads CSV content from a GCS bucket.
    Args:
        bucket_name (str): Name of the GCS bucket.
        file_name (str): Name of the CSV file.
    Returns:
        str: CSV file content as string.
    """
    try:
        logger.info(f"Reading CSV from GCS bucket '{bucket_name}', file '{file_name}'")
        storage_client = storage.Client(project=PROJECT_ID)
        blob = storage_client.bucket(bucket_name).blob(file_name)
        content = blob.download_as_text()
        logger.debug(f"Downloaded content length: {len(content)}")
        return content
    except GoogleAPIError as e:
        logger.error(f"GCS API error reading file '{file_name}': {e}")
        raise
    except Exception as e:
        logger.error(f"General error reading file '{file_name}': {e}")
        raise


# ---------------------------------------------------------------------
# CSV Row Parsing (FIXED - Labels Column Issue)
# ---------------------------------------------------------------------
def parse_csv_row(
    row: Dict[str, str],
    row_num: int,
    logger_inst,
    enable_features: bool = False
) -> Optional[Dict]:
    """
    Normalize a CSV row into a strongly-typed dict.
    FIXED: Now correctly maps labels_str column.
    Headers: parent_category,category,term,description,synonyms,related_terms,labels_str
    """
    log = logger_inst or logger

    term = (row.get("term") or "").strip()
    if not term:
        log.warning(f"Row {row_num}: Missing term, skipping.")
        audit_logger.warning("TERM_MISSING", "Term missing in CSV row", {"row_num": row_num})
        return None

    # FIXED: Correct column name for labels
    return {
        "category": (row.get("category") or "").strip(),
        "parent_category": (row.get("parent_category") or "").strip(),
        "term": term,
        "description": (row.get("description") or "").strip(),
        "synonyms": (row.get("synonyms") or "").strip() if enable_features else "",
        "related_terms": (row.get("related_terms") or "").strip() if enable_features else "",
        "labels_str": (row.get("labels_str") or "").strip() if enable_features else "",  # FIXED: was "labels"
    }


# ---------------------------------------------------------------------
# Helpers---> Hash Related
# ---------------------------------------------------------------------

def compute_csv_hash(content: str) -> str:
    """
    Computes MD5 hash of the CSV content.

    Args:
        content (str): CSV file content as string.
    Returns:
        str: MD5 hash string.
    """
    try:
        hash_val = hashlib.md5(content.encode("utf-8")).hexdigest()
        logger.debug(f"Computed MD5 hash: {hash_val}")
        return hash_val
    except Exception as e:
        logger.error(f"Error computing hash: {e}")
        raise

def save_last_csv_hash(new_hash: str) -> None:
    """
    Saves the MD5 hash of the last CSV processed to GCS.

    Args:
        new_hash (str): The new hash string.
    """
    try:
        logger.info(f"Saving new hash to GCS: {new_hash}")
        storage_client = storage.Client(project=PROJECT_ID)
        blob = storage_client.bucket(GCS_BUCKET_NAME).blob(HASH_FILE)
        blob.upload_from_string(new_hash)
        logger.debug("Hash saved successfully")
    except GoogleAPIError as e:
        logger.error(f"GCS API error saving hash: {e}")
        raise
    except Exception as e:
        logger.error(f"General error saving hash: {e}")
        raise


def get_last_csv_hash() -> Optional[str]:
    """
    Retrieves the last CSV hash from GCS.

    Returns:
        Optional[str]: Last hash string if exists, else None.
    """
    try:
        logger.info(f"Retrieving last CSV hash from GCS file '{HASH_FILE}'")
        storage_client = storage.Client(project=PROJECT_ID)
        blob = storage_client.bucket(GCS_BUCKET_NAME).blob(HASH_FILE)
        if blob.exists():
            hash_str = blob.download_as_text().strip()
            logger.debug(f"Last CSV hash retrieved: {hash_str}")
            return hash_str
        logger.warning(f"No hash file found at {HASH_FILE}")
        return None
    except GoogleAPIError as e:
        logger.error(f"GCS API error retrieving hash: {e}")
        raise
    except Exception as e:
        logger.error(f"General error retrieving hash: {e}")
        raise

# ---------Get count of categories & terms from csv----------
def get_expected_counts_from_csv(csv_content: str) -> Tuple[int, int]:
    """
    Parses CSV content and returns expected counts of categories and terms.
    """
    reader = csv.DictReader(StringIO(csv_content))
    categories = set()
    terms = 0

    for row in reader:
        cat = (row.get("category") or "").strip()
        parent_cat = (row.get("parent_category") or "").strip()
        if cat:
            categories.add(cat)
        elif parent_cat:
            categories.add(parent_cat)
        term = row.get("term", "").strip()
        if term:
            terms += 1

    return len(categories), terms

#-------------------------------------------------------------------------------------
# Addition to common/util/file_parser.py - CSVManager Class
"""
CSVManager class for pure CSV parsing and analysis.
Pure CSV operations with no glossary business logic.
Returns structured data for other components to process.
"""

class CSVManager:
    """
    Pure CSV parsing and analysis manager.
    Handles CSV content parsing with no knowledge of glossary business logic.
    Returns structured data for other components to process.
    """

    def __init__(self, config: Dict[str, Any], logger_inst, audit_logger: AuditLogger):
        """Initialize with shared configuration and logging."""
        self.config = config
        self.logger = logger_inst or logger
        self.audit_logger = audit_logger
        self.enable_features = config.get("ENABLE_ENHANCED_GLOSSARY_FEATURES", "true").lower() == "true"

        self.logger.info("✅ CSVManager initialized successfully")
        self.audit_logger.info("CSV_MANAGER_INIT", "CSV Manager initialized", {
            "enhanced_features": self.enable_features
        })

    def parse_csv_content(self, csv_content: str) -> Dict[str, Any]:
        """
        Parse CSV content and return structured data.
        Pure CSV parsing - no glossary business logic.

        Returns:
        {
            "parsed_rows": [...],           # List of parsed and validated rows
            "category_data": {...},         # Category->parent mapping from CSV
            "validation_errors": [...],     # CSV structure/validation issues
            "stats": {...},                # Counts and analysis
            "raw_structure": {...}         # Raw CSV structure info
        }
        """
        try:
            self.audit_logger.info("CSV_PARSE_START", "Starting CSV content parsing", {
                "content_length": len(csv_content),
                "enhanced_features": self.enable_features
            })

            # Parse CSV content
            parsed_data = self._parse_csv_rows(csv_content)

            # Extract category structure
            category_data = self._extract_category_data(parsed_data["valid_rows"])

            # Generate statistics
            stats = self._generate_csv_stats(parsed_data, category_data)

            # Validate CSV structure
            validation_errors = self._validate_csv_structure(parsed_data, category_data)

            result = {
                "parsed_rows": parsed_data["valid_rows"],
                "category_data": category_data,
                "validation_errors": validation_errors,
                "stats": stats,
                "raw_structure": {
                    "total_rows_processed": parsed_data["total_rows"],
                    "valid_rows": len(parsed_data["valid_rows"]),
                    "invalid_rows": len(parsed_data["invalid_rows"]),
                    "headers_detected": parsed_data["headers"]
                }
            }

            self.audit_logger.info("CSV_PARSE_SUCCESS", "CSV parsing completed successfully", {
                "total_rows": parsed_data["total_rows"],
                "valid_rows": len(parsed_data["valid_rows"]),
                "validation_errors": len(validation_errors),
                "categories_found": len(category_data)
            })

            return result

        except Exception as e:
            self.audit_logger.error("CSV_PARSE_ERROR", "CSV parsing failed", {"error": str(e)})
            self.logger.error(f"CSV parsing error: {e}")
            raise ValueError(f"CSV parsing failed: {e}")

    def _parse_csv_rows(self, csv_content: str) -> Dict[str, Any]:
        """Parse CSV rows using existing parse_csv_row function."""
        try:
            reader = csv.DictReader(StringIO(csv_content))

            valid_rows = []
            invalid_rows = []
            total_rows = 0
            headers = list(reader.fieldnames) if reader.fieldnames else []

            for row_num, row in enumerate(reader, 1):
                total_rows += 1
                try:
                    # Use existing parse_csv_row function
                    parsed_row = parse_csv_row(row, row_num, self.logger, self.enable_features)

                    if parsed_row:
                        valid_rows.append({
                            **parsed_row,
                            "source_row_num": row_num
                        })
                    else:
                        invalid_rows.append({
                            "row_num": row_num,
                            "raw_row": dict(row),
                            "error": "Failed validation in parse_csv_row"
                        })

                except Exception as e:
                    invalid_rows.append({
                        "row_num": row_num,
                        "raw_row": dict(row),
                        "error": str(e)
                    })
                    continue

            return {
                "valid_rows": valid_rows,
                "invalid_rows": invalid_rows,
                "total_rows": total_rows,
                "headers": headers
            }

        except Exception as e:
            self.logger.error(f"Error during CSV row parsing: {e}")
            raise

    def _extract_category_data(self, valid_rows: List[Dict[str, Any]]) -> Dict[str, Optional[str]]:
        """Extract category hierarchy data from parsed rows."""
        try:
            category_mapping = {}

            for row in valid_rows:
                category = row.get("category", "").strip()
                parent_category = row.get("parent_category", "").strip() or None

                if category:
                    # Only add if we haven't seen this category before, or if it has a parent
                    if category not in category_mapping or parent_category:
                        category_mapping[category] = parent_category

            self.logger.debug(f"Extracted {len(category_mapping)} categories from CSV")
            return category_mapping

        except Exception as e:
            self.logger.error(f"Error extracting category data: {e}")
            return {}

    def _validate_csv_structure(self, parsed_data: Dict, category_data: Dict) -> List[Dict[str, Any]]:
        """Validate CSV structure and return list of validation errors."""
        validation_errors = []

        try:
            # Check for required headers
            expected_headers = ["category", "term", "description"]
            if self.enable_features:
                expected_headers.extend(["synonyms", "related_terms", "labels_str"])

            missing_headers = []
            for header in expected_headers:
                if header not in parsed_data.get("headers", []):
                    missing_headers.append(header)

            if missing_headers:
                validation_errors.append({
                    "type": "missing_headers",
                    "severity": "error",
                    "message": f"Missing required headers: {missing_headers}",
                    "details": {"missing_headers": missing_headers}
                })

            # Check for empty required fields
            valid_rows = parsed_data.get("valid_rows", [])
            for row in valid_rows:
                row_num = row.get("source_row_num", 0)

                # Check required fields
                if not row.get("term", "").strip():
                    validation_errors.append({
                        "type": "missing_required_field",
                        "severity": "error",
                        "message": f"Row {row_num}: Missing required 'term' field",
                        "details": {"row_num": row_num, "field": "term"}
                    })

                if not row.get("category", "").strip() and not row.get("parent_category", "").strip():
                    validation_errors.append({
                        "type": "orphan_term",
                        "severity": "warning",
                        "message": f"Row {row_num}: Term '{row.get('term', '')}' has no category - will be assigned to default",
                        "details": {"row_num": row_num, "term": row.get("term", "")}
                    })

            # Validate category structure using existing function if available
            try:
                from glossaryservice.service.handlers.category_handler import validate_category_hierarchy, \
                    CategoryHierarchyError
                validate_category_hierarchy(category_data)
            except CategoryHierarchyError as che:
                validation_errors.append({
                    "type": "category_hierarchy_error",
                    "severity": "error",
                    "message": str(che),
                    "details": {"category_graph": category_data}
                })
            except ImportError:
                # category_handler not available yet
                pass
            except Exception as e:
                validation_errors.append({
                    "type": "category_validation_error",
                    "severity": "warning",
                    "message": f"Could not validate category hierarchy: {e}",
                    "details": {"error": str(e)}
                })

            return validation_errors

        except Exception as e:
            self.logger.error(f"Error during CSV structure validation: {e}")
            return [{
                "type": "validation_system_error",
                "severity": "error",
                "message": f"Validation system error: {e}",
                "details": {"error": str(e)}
            }]

    def _generate_csv_stats(self, parsed_data: Dict, category_data: Dict) -> Dict[str, Any]:
        """Generate comprehensive CSV statistics."""
        try:
            valid_rows = parsed_data.get("valid_rows", [])

            # Basic counts
            stats = {
                "total_rows_in_csv": parsed_data.get("total_rows", 0),
                "valid_rows_parsed": len(valid_rows),
                "invalid_rows_skipped": len(parsed_data.get("invalid_rows", [])),
                "total_categories": len(category_data),
                "total_terms": len(valid_rows)
            }

            # Feature usage stats
            if self.enable_features:
                terms_with_synonyms = sum(1 for row in valid_rows if row.get("synonyms", "").strip())
                terms_with_related = sum(1 for row in valid_rows if row.get("related_terms", "").strip())
                terms_with_labels = sum(1 for row in valid_rows if row.get("labels_str", "").strip())

                stats.update({
                    "terms_with_synonyms": terms_with_synonyms,
                    "terms_with_related_terms": terms_with_related,
                    "terms_with_labels": terms_with_labels,
                    "enhanced_features_usage": {
                        "synonyms_usage_percent": round((terms_with_synonyms / len(valid_rows) * 100),
                                                        2) if valid_rows else 0,
                        "related_terms_usage_percent": round((terms_with_related / len(valid_rows) * 100),
                                                             2) if valid_rows else 0,
                        "labels_usage_percent": round((terms_with_labels / len(valid_rows) * 100),
                                                      2) if valid_rows else 0
                    }
                })

            # Category distribution
            terms_by_category = {}
            orphan_terms = 0

            for row in valid_rows:
                category = row.get("category", "").strip()
                if not category and not row.get("parent_category", "").strip():
                    orphan_terms += 1
                    category = "orphan_terms"

                if category not in terms_by_category:
                    terms_by_category[category] = 0
                terms_by_category[category] += 1

            stats.update({
                "orphan_terms": orphan_terms,
                "terms_by_category": terms_by_category,
                "categories_with_terms": len([c for c in terms_by_category.keys() if c != "orphan_terms"])
            })

            return stats

        except Exception as e:
            self.logger.error(f"Error generating CSV stats: {e}")
            return {"error": str(e)}

    def analyze_csv_structure(self, csv_content: str) -> Dict[str, Any]:
        """
        Comprehensive CSV analysis without full parsing.
        Useful for preview/validation before actual processing.
        """
        try:
            self.audit_logger.info("CSV_ANALYSIS_START", "Starting CSV structure analysis")

            # Quick header analysis
            reader = csv.DictReader(StringIO(csv_content))
            headers = list(reader.fieldnames) if reader.fieldnames else []

            # Sample first few rows for analysis
            sample_rows = []
            row_count = 0

            for row in reader:
                sample_rows.append(dict(row))
                row_count += 1
                if len(sample_rows) >= 5:  # Sample first 5 rows
                    break

            # Continue counting remaining rows
            for row in reader:
                row_count += 1

            # Expected counts using existing function
            expected_categories, expected_terms = get_expected_counts_from_csv(csv_content)

            analysis = {
                "structure_analysis": {
                    "headers_found": headers,
                    "total_rows_estimated": row_count,
                    "sample_rows": sample_rows[:3],  # Return only first 3 as sample
                    "has_required_headers": all(h in headers for h in ["category", "term", "description"])
                },
                "content_preview": {
                    "expected_categories": expected_categories,
                    "expected_terms": expected_terms,
                    "enhanced_features_detected": self.enable_features and any(
                        h in headers for h in ["synonyms", "related_terms", "labels_str"])
                },
                "recommendations": self._generate_analysis_recommendations(headers, row_count)
            }

            self.audit_logger.info("CSV_ANALYSIS_SUCCESS", "CSV analysis completed", {
                "total_rows": row_count,
                "headers_count": len(headers),
                "expected_terms": expected_terms
            })

            return analysis

        except Exception as e:
            self.audit_logger.error("CSV_ANALYSIS_ERROR", "CSV analysis failed", {"error": str(e)})
            return {"error": str(e), "analysis_failed": True}

    def _generate_analysis_recommendations(self, headers: List[str], row_count: int) -> List[str]:
        """Generate recommendations based on CSV analysis."""
        recommendations = []

        # Header recommendations
        required_headers = ["category", "term", "description"]
        missing_headers = [h for h in required_headers if h not in headers]

        if missing_headers:
            recommendations.append(f"Add missing required headers: {missing_headers}")

        # Enhanced features recommendations
        if self.enable_features:
            enhanced_headers = ["synonyms", "related_terms", "labels_str"]
            missing_enhanced = [h for h in enhanced_headers if h not in headers]
            if missing_enhanced:
                recommendations.append(f"Consider adding enhanced feature headers: {missing_enhanced}")

        # Size recommendations
        if row_count > 1000:
            recommendations.append("Large CSV detected - consider incremental sync for better performance")
        elif row_count > 5000:
            recommendations.append("WARNING: CSV exceeds Dataplex glossary limit of 5,000 terms")

        # Structure recommendations
        if "parent_category" not in headers:
            recommendations.append("Add 'parent_category' header for hierarchical category support")

        return recommendations

    def get_parsing_stats(self) -> Dict[str, Any]:
        """Get CSV manager statistics and health."""
        return {
            "status": "healthy",
            "enhanced_features_enabled": self.enable_features,
            "supported_headers": {
                "required": ["category", "term", "description"],
                "optional": ["parent_category"],
                "enhanced": ["synonyms", "related_terms", "labels_str"] if self.enable_features else []
            },
            "limits": {
                "max_terms_per_glossary": 5000,
                "max_category_depth": 3,
                "max_labels_per_term": 64
            }
        }