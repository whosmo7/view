"""Send one fan-question trace through the real /api/ask path and print its Langfuse URL.

    uv run python scripts/smoke_trace.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app
from app.tracing import LANGFUSE_ENABLED, langfuse

client = TestClient(app)
r = client.post("/api/ask", json={"question": "Why is our left side exposed?", "replay_time_s": 1800, "user_id": "smoke-test"})
r.raise_for_status()
body = r.json()
langfuse.flush()
print("answer:", body["answer"][:200])
print("simulation_ok:", body["simulation_ok"])
print("trace_id:", body["trace_id"])
print("trace_url:", body["trace_url"] if LANGFUSE_ENABLED else "(Langfuse keys not set, nothing sent)")
