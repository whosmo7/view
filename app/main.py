"""Backend for View / Matchday Voice League.

One fan question = one Langfuse trace:
  fan-question (span, root)
    match-state      (retriever)  only data up to replay time
    feature-summary  (span)       transparent workload / shape indicators
    modal-simulation (tool)       parallel scenario rollouts on Modal
    claude-answer    (generation) grounded answer
  + scores: grounded, simulation_completed

The match-state and features are stubs until Milestone 1/2 of docs/PLAN.md.
"""

from app.tracing import LANGFUSE_ENABLED, langfuse, propagate_attributes, trace_url  # noqa: I001  (loads .env first)

import os
import uuid

from fastapi import FastAPI
from pydantic import BaseModel

MATCH_ID = "metrica-sample-game-1"
MODEL = os.getenv("VIEW_MODEL", "claude-sonnet-5-5")
MODAL_APP_NAME = os.getenv("MODAL_APP_NAME", "view-sim")

app = FastAPI(title="View: Matchday Voice League")


class AskRequest(BaseModel):
    question: str
    replay_time_s: float = 0.0
    user_id: str = "demo-fan"
    session_id: str | None = None


# ---------- steps (replace stubs as milestones land) ----------

def get_match_state(replay_time_s: float) -> dict:
    """Milestone 1: read data/Sample_Game_1 and return only frames/events <= replay_time_s."""
    return {"match_id": MATCH_ID, "replay_time_s": replay_time_s, "score": "0-0", "recent_events": [], "stub": True}


def summarise_features(state: dict) -> dict:
    """Milestone 2: workload, speed drop (fatigue proxy), width, line height from tracking."""
    return {"fatigue_index_home_left": 0.8, "home_width_m": 52.0, "stub": True}


def run_simulation(features: dict) -> dict:
    scenarios = [
        {"name": "current-lineup", "horizon_min": 10, "fatigue_index": features["fatigue_index_home_left"], "width_m": features["home_width_m"], "change": None},
        {"name": "sub-left-back", "horizon_min": 10, "fatigue_index": features["fatigue_index_home_left"], "width_m": features["home_width_m"], "change": "fresh LB"},
    ]
    try:
        import modal

        fn = modal.Function.from_name(MODAL_APP_NAME, "simulate_scenario")
        return {"ok": True, "scenarios": list(fn.map(scenarios))}
    except Exception as e:  # keep the demo alive; the trace shows the failure
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "scenarios": []}


def answer_with_claude(question: str, evidence: dict) -> tuple[str, dict]:
    """Returns (answer, usage). Falls back to a canned answer if no API key."""
    system = (
        "You are a matchday assistant. Answer in 2-3 short sentences using ONLY the evidence JSON. "
        "Quote the numbers you rely on. Fatigue is an estimate, never a medical claim. "
        "If the evidence cannot answer, say so."
    )
    if not os.getenv("ANTHROPIC_API_KEY"):
        return "(no ANTHROPIC_API_KEY set) Evidence: " + str(evidence)[:300], {}
    import anthropic

    msg = anthropic.Anthropic().messages.create(
        model=MODEL,
        max_tokens=300,
        system=system,
        messages=[{"role": "user", "content": f"Question: {question}\n\nEvidence: {evidence}"}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    return text, {"input": msg.usage.input_tokens, "output": msg.usage.output_tokens}


# ---------- routes ----------

@app.get("/api/health")
def health():
    return {"ok": True, "langfuse": LANGFUSE_ENABLED, "model": MODEL}


@app.post("/api/ask")
def ask(req: AskRequest):
    session_id = req.session_id or f"replay-{uuid.uuid4().hex[:8]}"
    with langfuse.start_as_current_observation(
        as_type="span", name="fan-question", input={"question": req.question, "replay_time_s": req.replay_time_s}
    ) as root:
        with propagate_attributes(
            user_id=req.user_id,
            session_id=session_id,
            metadata={"match_id": MATCH_ID, "replay_time_s": str(req.replay_time_s)},
            tags=["ask", MATCH_ID],
            trace_name="fan-question",
        ):
            with langfuse.start_as_current_observation(as_type="retriever", name="match-state", input={"replay_time_s": req.replay_time_s}) as obs:
                state = get_match_state(req.replay_time_s)
                obs.update(output=state)

            with langfuse.start_as_current_observation(as_type="span", name="feature-summary", input={"replay_time_s": req.replay_time_s}) as obs:
                features = summarise_features(state)
                obs.update(output=features)

            with langfuse.start_as_current_observation(as_type="tool", name="modal-simulation", input=features) as obs:
                sim = run_simulation(features)
                obs.update(output=sim, level="DEFAULT" if sim["ok"] else "WARNING")

            evidence = {"match_state": state, "features": features, "simulation": sim["scenarios"]}
            with langfuse.start_as_current_observation(
                as_type="generation", name="claude-answer", model=MODEL,
                input={"question": req.question, "evidence": evidence},
            ) as gen:
                answer, usage = answer_with_claude(req.question, evidence)
                gen.update(output=answer, usage_details=usage or None)

            langfuse.score_current_trace(name="simulation_completed", value=sim["ok"], data_type="BOOLEAN")
            root.update(output={"answer": answer})
            trace_id = langfuse.get_current_trace_id()

    return {
        "answer": answer,
        "evidence": evidence,
        "simulation_ok": sim["ok"],
        "session_id": session_id,
        "trace_id": trace_id,
        "trace_url": trace_url(trace_id),
    }


@app.on_event("shutdown")
def _flush():
    langfuse.flush()
