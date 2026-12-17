"""Backend for View / Matchday Voice League.

The server owns the replay clock for each session, so neither the assistant nor the prediction
UI can see past the current replay time. Langfuse traces:
  fan-question, what-if-simulation  (app/agent.py)
  prediction-submitted, prediction-resolved  (below) + score "prediction_correct" on the submit trace
"""

from app.tracing import LANGFUSE_ENABLED, langfuse, propagate_attributes, trace_url  # noqa: I001  (loads .env first)

import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import league
from app.agent import MODEL, ask as agent_ask, custom_what_if, simulate as agent_simulate
from app.match import MATCH_ID, get_match, key_moments

app = FastAPI(title="View: Matchday Voice League")
STATIC = Path(__file__).resolve().parent / "static"
SESSIONS: dict[str, dict] = {}


# ---------- replay sessions (server-owned clock) ----------

def _now_t(s: dict) -> float:
    m = get_match()
    t = s["t_base"] + ((time.time() - s["wall_base"]) * s["speed"] if s["playing"] else 0.0)
    if t >= m.duration:
        t, s["playing"] = m.duration, False
        s["t_base"], s["wall_base"] = t, time.time()
    return t


def _session(sid: str) -> dict:
    if sid not in SESSIONS:
        raise HTTPException(404, "unknown session")
    return SESSIONS[sid]


class NewSession(BaseModel):
    user_id: str = "you"
    name: str = "You"
    start_t: float = 0.0


class Control(BaseModel):
    action: str             # play | pause | speed | jump
    value: float = 0.0


class Ask(BaseModel):
    question: str


class WhatIf(BaseModel):
    code: str


class Predict(BaseModel):
    card_id: str = ""
    choice: str = ""
    text: str = ""
    quote_id: str = ""


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "langfuse": LANGFUSE_ENABLED, "model": MODEL, "match": MATCH_ID}


@app.post("/api/session")
def new_session(req: NewSession):
    get_match()
    sid = f"replay-{uuid.uuid4().hex[:8]}"
    SESSIONS[sid] = {"user_id": req.user_id, "name": req.name, "t_base": req.start_t, "wall_base": time.time(),
                     "playing": False, "speed": 10.0, "resolved_seen": []}
    league.ensure_user(req.user_id, req.name)
    return {"session_id": sid}


@app.post("/api/session/{sid}/control")
def control(sid: str, req: Control):
    s = _session(sid)
    m = get_match()
    t = _now_t(s)
    if req.action == "play":
        s["playing"] = True
    elif req.action == "pause":
        s["playing"] = False
    elif req.action == "speed":
        s["speed"] = max(1.0, min(req.value, 120.0))
    elif req.action == "jump":   # forward only: no rewinding to change a prediction
        t = min(t + max(req.value, 0.0), m.duration)
    else:
        raise HTTPException(400, "unknown action")
    s["t_base"], s["wall_base"] = t, time.time()
    return {"t": t, "playing": s["playing"], "speed": s["speed"]}


_feat_cache: dict[int, dict] = {}
_moments_cache: dict[int, list] = {}


def _moments(t: float) -> list:
    key = int(t // 5)
    if key not in _moments_cache:
        _moments_cache.clear() if len(_moments_cache) > 500 else None
        _moments_cache[key] = key_moments(get_match(), key * 5.0)
    return _moments_cache[key]


def _features(t: float) -> dict:
    key = int(t // 5)
    if key not in _feat_cache:
        _feat_cache.clear() if len(_feat_cache) > 500 else None
        _feat_cache[key] = get_match().features(key * 5)
    return _feat_cache[key]


def _trace_resolution(sid: str, s: dict, p: dict) -> None:
    correct = p["awarded"] > 0
    with langfuse.start_as_current_observation(
        as_type="span", name="prediction-resolved",
        input={"question": p["question"], "choice": p["choice"], "rule": p["rule"]},
    ) as root, propagate_attributes(
        user_id=s["user_id"], session_id=sid, trace_name="prediction-resolved", tags=["prediction", p["card_type"], MATCH_ID],
        metadata={"match_id": MATCH_ID, "prediction_id": p["id"]},
    ):
        with langfuse.start_as_current_observation(as_type="tool", name="resolve-from-match-data",
                                                   input={"card_type": p["card_type"], "t_submit": p["t_submit"], "t_resolve": p["t_resolve"]}) as o:
            o.update(output={"outcome": p["outcome"]})
        root.update(output={"outcome": p["outcome"], "correct": correct, "points": p["awarded"]})
        langfuse.score_current_trace(name="prediction_correct", value=correct, data_type="BOOLEAN")
    if p.get("trace_id"):   # also score the original submission trace
        langfuse.create_score(name="prediction_correct", value=1 if correct else 0, trace_id=p["trace_id"], data_type="BOOLEAN",
                              comment=f"outcome: {p['outcome']}")


@app.get("/api/session/{sid}/state")
def state(sid: str):
    s = _session(sid)
    m = get_match()
    t = _now_t(s)
    feat = _features(t)
    newly = league.resolve_due(m, sid, t)
    for p in newly:
        _trace_resolution(sid, s, p)
    H = feat["teams"]["Home"]
    entries = H["opponent_final_third_entries"]
    board = league.leaderboard(sid)
    if not any(r["user_id"] == s["user_id"] for r in board):
        board.append({"user_id": s["user_id"], "name": s["name"], "points": 0, "played": 0, "seeded": 0})
    return {
        "clock": m.clock(t), "playing": s["playing"], "speed": s["speed"],
        "score": m.score(t), "frame": m.frame(t), "recent_events": m.recent_events(t, 6),
        "insight": {
            "most_tired": H["most_tired"][:3],
            "opp_entries": entries,
            "exposed_side": max(entries, key=entries.get),
            "width_m": H["width_m"], "line_m": H["defensive_line_m_from_goal"], "attacking": H["attacking"],
            "note": feat["note"],
        },
        "moments": _moments(t),
        "cards": league.offered_cards(m, t, feat),
        "predictions": league.user_predictions(sid, s["user_id"]),
        "newly_resolved": newly,
        "leaderboard": board,
    }


@app.post("/api/session/{sid}/ask")
def ask(sid: str, req: Ask):
    s = _session(sid)
    t = _now_t(s)
    out = agent_ask(get_match(), req.question, t, s["user_id"], sid)
    langfuse.flush()
    return out


@app.post("/api/session/{sid}/simulate")
def simulate(sid: str):
    s = _session(sid)
    t = _now_t(s)
    out = agent_simulate(get_match(), t, s["user_id"], sid)
    langfuse.flush()
    return out


@app.post("/api/session/{sid}/what-if")
def what_if(sid: str, req: WhatIf):
    s = _session(sid)
    if len(req.code) > 4000:
        raise HTTPException(400, "keep the scenario under 4000 characters")
    t = _now_t(s)
    out = custom_what_if(get_match(), req.code, t, s["user_id"], sid)
    langfuse.flush()
    return out


@app.post("/api/session/{sid}/odds")
def odds(sid: str, req: Predict):
    """Price the fan's own prediction on Modal before they lock it. Returns a quote they must confirm."""
    s = _session(sid)
    m = get_match()
    t = _now_t(s)
    try:
        card, choice = league.parse_free(m, t, req.text[:300])
    except ValueError as e:
        raise HTTPException(400, str(e))
    with langfuse.start_as_current_observation(
        as_type="agent", name="prediction-odds", input={"fan_words": req.text, "question": card["question"]},
    ) as root, propagate_attributes(
        user_id=s["user_id"], session_id=sid, trace_name="prediction-odds", tags=["prediction", "odds", card["card_id"], MATCH_ID],
        metadata={"match_id": MATCH_ID, "replay_t": str(round(t, 1))},
    ):
        with langfuse.start_as_current_observation(as_type="tool", name="modal-odds", input={"card": card["card_id"], "choice": choice}) as tool:
            q = league.price(m, t, card, choice)
            tool.update(output={k: v for k, v in q.items() if k != "sim"}, metadata={"sim": q["sim"]})
        trace_id = langfuse.get_current_trace_id()
        root.update(output={"p": q["p"], "points": q["points"], "source": q["source"]})
    langfuse.flush()
    qid = uuid.uuid4().hex[:10]
    s["quote"] = {"id": qid, "card": {**card, "points": q["points"]}, "choice": choice, "text": req.text}
    return {"quote_id": qid, "question": card["question"], "choice": choice, "p": q["p"], "points": q["points"],
            "source": q["source"], "horizon_min": q["horizon_min"], "rule": card["rule"], "trace_url": trace_url(trace_id)}


@app.post("/api/session/{sid}/predict")
def predict(sid: str, req: Predict):
    s = _session(sid)
    m = get_match()
    t = _now_t(s)                        # lock time = server replay time, not client time
    quote = s.get("quote") if req.quote_id else None
    if req.quote_id:
        if not quote or quote["id"] != req.quote_id:
            raise HTTPException(400, "those odds have expired, ask again")
        card, s["quote"] = quote["card"], None
        req = Predict(card_id=card["card_id"], choice=quote["choice"], text=quote["text"])
    elif req.text.strip():
        try:
            card, choice = league.parse_free(m, t, req.text[:300])
        except ValueError as e:
            raise HTTPException(400, str(e))
        req = Predict(card_id=card["card_id"], choice=choice, text=req.text)
    else:
        cards = {c["card_id"]: c for c in league.offered_cards(m, t, _features(t))}
        card = cards.get(req.card_id)
        if not card:
            raise HTTPException(400, "card not available at this replay time")
    if req.choice not in card["choices"]:
        raise HTTPException(400, "invalid choice")
    with langfuse.start_as_current_observation(
        as_type="span", name="prediction-submitted", input={"question": card["question"], "choice": req.choice, "fan_words": req.text},
    ) as root, propagate_attributes(
        user_id=s["user_id"], session_id=sid, trace_name="prediction-submitted", tags=["prediction", card["card_id"], MATCH_ID],
        metadata={"match_id": MATCH_ID, "replay_t": str(round(t, 1)), "card_type": card["type"]},
    ):
        trace_id = langfuse.get_current_trace_id()
        row = league.submit(m, sid, s["user_id"], t, card, req.choice, trace_id)
        root.update(output={"prediction_id": row["id"], "locked_at": m.clock(t)["label"], "rule": card["rule"],
                            "resolves_at": m.clock(card["t_resolve"])["label"] if card["t_resolve"] else "next Home substitution"})
    langfuse.flush()
    return {**row, "trace_url": trace_url(trace_id)}


@app.on_event("shutdown")
def _flush():
    langfuse.flush()
