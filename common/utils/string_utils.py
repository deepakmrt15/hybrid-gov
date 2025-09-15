import re

import torch
from typing import Tuple, Dict, List, Optional, Any, Union
from auditloggingservice.audit_logger import AuditLogger
from common.config.logging_config import setup_logger

logger = setup_logger("string_utils")

def sanitize_id(name: str) -> str:
    """
    Convert display name to a Dataplex-compatible ID:
      - lowercase
      - spaces/underscores -> hyphens
      - strip non-alphanumeric/hyphen
      - compress multiple hyphens
    """
    name = safe_tensor_to_string(name)
    name = name.lower()
    name = re.sub(r"[ _]+", "-", name)
    name = re.sub(r"[^a-z0-9-]", "", name)
    return re.sub(r"-+", "-", name).strip("-")

# ---------------------------------------------------------------------
# Tensor Conversion Utilities
# ---------------------------------------------------------------------
def safe_tensor_to_python(val: Any) -> Any:
    """
    Safest tensor conversion - handles all tensor edge cases.
    """
    if not hasattr(val, 'numel') or not hasattr(val, 'item'):
        # Not a tensor, return as-is
        return val

    try:
        # Check if it's a tensor
        if isinstance(val, torch.Tensor):
            # Handle different tensor shapes
            if val.numel() == 0:  # Empty tensor
                return None
            elif val.numel() == 1:  # Single value tensor
                return val.item()
            else:  # Multi-value tensor
                return val.cpu().detach().tolist()
        else:
            return val
    except Exception as e:
        logger.warning(f"Tensor conversion warning: {e}, falling back to string conversion")
        return str(val)

    # -------------------------------------------------------------------------------------------------------
def safe_tensor_to_string(val: Any) -> str:
        """
        Safely convert tensor or any value to string.
        """
        try:
            if hasattr(val, 'numel') and hasattr(val, 'item'):  # It's a tensor
                if val.numel() == 0:
                    return ""
                elif val.numel() == 1:
                    return str(val.item())
                else:
                    return str(val.cpu().detach().tolist())
            return str(val)
        except Exception as e:
            logger.warning(f"String conversion warning for {type(val)}: {e}")
            return f"<conversion_error:{type(val).__name__}>"
 # -------------------------------------------------------------------------------------------------------