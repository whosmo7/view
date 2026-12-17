"""Run the demo loop once through the real API and print the Langfuse trace links.

    uv run python scripts/smoke_trace.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.tracing import LANGFUSE_ENABLED, langfuse  # noqa: E402

c = TestClient(app)
sid = c.post("/api/session", json={"user_id": "smoke-test", "name": "Smoke test", "start_t": 1500}).json()["session_id"]
r = c.post(f"/api/session/{sid}/ask", json={"question": "Should the manager make a change?"}).json()
print("answer:", r["answer"])
print("source:", r["answer_source"], "| grounded:", r["grounded"], "| modal ok:", (r["simulation"] or {}).get("ok"))
p = c.post(f"/api/session/{sid}/predict", json={"card_id": "next_shot", "choice": "Home"}).json()
c.post(f"/api/session/{sid}/control", json={"action": "jump", "value": 700})
res = c.get(f"/api/session/{sid}/state").json()["newly_resolved"]
print("prediction:", p["choice"], "->", [(x["outcome"], x["awarded"]) for x in res])
langfuse.flush()
if LANGFUSE_ENABLED:
    print("ask trace:", r["trace_url"])
    print("prediction trace:", p["trace_url"])
else:
    print("Langfuse keys not set in .env: nothing was sent.")
