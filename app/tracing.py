"""Langfuse setup. Import this module before anything that should be traced.

Env vars are loaded first so the Langfuse client sees the keys.
If keys are missing, the SDK still works but sends nothing (useful offline).
"""

from dotenv import load_dotenv

load_dotenv()

import os  # noqa: E402

def _real(key: str) -> bool:
    v = os.getenv(key, "")
    return bool(v) and not v.endswith("...") and "YOUR_" not in v


LANGFUSE_ENABLED = _real("LANGFUSE_PUBLIC_KEY") and _real("LANGFUSE_SECRET_KEY")
if not LANGFUSE_ENABLED:   # placeholders from .env.example: run without exporting (no 401 spam)
    os.environ.pop("LANGFUSE_PUBLIC_KEY", None)
    os.environ.pop("LANGFUSE_SECRET_KEY", None)
if not _real("ANTHROPIC_API_KEY"):
    os.environ.pop("ANTHROPIC_API_KEY", None)

from langfuse import get_client, observe, propagate_attributes  # noqa: E402

langfuse = get_client()


def trace_url(trace_id: str | None) -> str | None:
    """Link to the trace in the Langfuse UI, for the demo button."""
    if not trace_id or not LANGFUSE_ENABLED:
        return None
    try:
        return langfuse.get_trace_url(trace_id=trace_id)
    except Exception:
        return None


__all__ = ["langfuse", "observe", "propagate_attributes", "trace_url", "LANGFUSE_ENABLED"]
