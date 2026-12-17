"""Langfuse setup. Import this module before anything that should be traced.

Env vars are loaded first so the Langfuse client sees the keys.
If keys are missing, the SDK still works but sends nothing (useful offline).
"""

from dotenv import load_dotenv

load_dotenv()

import os  # noqa: E402

from langfuse import get_client, observe, propagate_attributes  # noqa: E402

langfuse = get_client()
LANGFUSE_ENABLED = bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def trace_url(trace_id: str | None) -> str | None:
    """Link to the trace in the Langfuse UI, for the demo button."""
    if not trace_id or not LANGFUSE_ENABLED:
        return None
    try:
        return langfuse.get_trace_url(trace_id=trace_id)
    except Exception:
        return None


__all__ = ["langfuse", "observe", "propagate_attributes", "trace_url", "LANGFUSE_ENABLED"]
