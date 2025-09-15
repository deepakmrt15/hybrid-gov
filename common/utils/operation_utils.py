#common/utils/operation_utils.py

import time
from typing import Any, Dict


# ---------------------------------------------------------------------
# Long-running operations
# ---------------------------------------------------------------------
def wait_for_operation(service_obj, op_name: str, max_wait: int = 60, initial_backoff: int = 1, max_backoff: int = 5) -> Dict[str, Any]:
    """
    Poll a long-running GCP operation until done or timeout.
    Returns the operation response dict if successful.
    """
    start = time.time()
    backoff = initial_backoff
    while True:
        result = service_obj.projects().locations().operations().get(name=op_name).execute()
        if result.get("done"):
            if "error" in result:
                raise RuntimeError(f"Operation failed: {result['error']}")
            return result.get("response", {})
        if time.time() - start > max_wait:
            raise RuntimeError(f"Operation polling timed out after {max_wait}s for {op_name}")
        time.sleep(backoff)
        backoff = min(backoff * 2, max_backoff)

