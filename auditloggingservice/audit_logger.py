# auditloggingservice/audit_logger.py
import json
import logging
import threading
from datetime import datetime
from typing import Optional, Dict, Any


class AuditLogger:
    """
    Thread-safe structured audit logger for service/agent events.
    Logs events as JSON with timestamp, service name, level, event, message, and optional metadata.
    """
    def __init__(self, service_name: str, log_level: int = logging.INFO, log_file: Optional[str] = None):
        self.service_name = service_name
        self.logger = logging.getLogger(service_name)
        self.logger.setLevel(log_level)

        formatter = logging.Formatter('%(message)s')

        # Clear existing handlers to avoid duplicate logging
        if self.logger.hasHandlers():
            self.logger.handlers.clear()

        if log_file:
            fh = logging.FileHandler(log_file, encoding="utf-8")
            fh.setFormatter(formatter)
            self.logger.addHandler(fh)
        else:
            ch = logging.StreamHandler()
            ch.setFormatter(formatter)
            self.logger.addHandler(ch)

        self._lock = threading.Lock()

    def _log(self, level: int, event_type: str, message: str, metadata: Optional[Dict[str, Any]] = None):
        """
        Internal logging method for structured JSON output.
        """
        entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "service": self.service_name,
            "level": logging.getLevelName(level),
            "event": event_type,
            "message": message,
            "metadata": metadata or {}
        }
        log_text = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            self.logger.log(level, log_text)

    def info(self, event_type: str, message: str, metadata: Optional[Dict[str, Any]] = None):
        self._log(logging.INFO, event_type, message, metadata)

    def warning(self, event_type: str, message: str, metadata: Optional[Dict[str, Any]] = None):
        self._log(logging.WARNING, event_type, message, metadata)

    def error(self, event_type: str, message: str, metadata: Optional[Dict[str, Any]] = None):
        self._log(logging.ERROR, event_type, message, metadata)

    def debug(self, event_type: str, message: str, metadata: Optional[Dict[str, Any]] = None):
        self._log(logging.DEBUG, event_type, message, metadata)

    def log_event(self, event_type, details, metadata=None):
        payload = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "event": event_type,
            "message": details,
            "metadata": metadata or {},
        }
        self.logger.info(json.dumps(payload))

# ------------------------------
# Example usage for testing
# ------------------------------
if __name__ == "__main__":
    audit_logger = AuditLogger("glossary-agent", log_file="audit.log")

    audit_logger.info("SYNC_START", "Starting glossary sync", {"triggered_by": "scheduler"})
    audit_logger.info("TERM_CREATED", "Created term", {"term": "data_governance", "category": "governance"})
    audit_logger.warning(
        "TERM_REJECTED",
        "Rejected term due to naming policy violation",
        {"term": "Bad_Term!", "reason": "Must be uppercase with underscores"}
    )
    audit_logger.error(
        "SYNC_FAILED",
        "Glossary sync failed due to API error",
        {"error_code": 500, "api": "Dataplex"}
    )
