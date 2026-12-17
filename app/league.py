"""Prediction cards, scoring and the mini-league (SQLite in data/view.db).

Every card is resolvable from the Metrica data; nothing is invented:
- match_event   "Who takes the next shot in the next 10 min?"  -> SHOT events
- substitution  "Who is the next Home player to come off?"     -> subs detected from tracking
- tactical      "Who completes more passes in the next 10 min?" -> PASS events

A prediction locks at the replay time it is submitted and is scored only when the
replay clock reaches its resolution time.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path

from app.match import Match

DB = Path(__file__).resolve().parents[1] / "data" / "view.db"
WINDOW = 600.0
SEEDED = [("ana", "Ana", 40), ("kofi", "Kofi", 30), ("priya", "Priya", 25), ("sam", "Sam", 10)]


def db() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, name TEXT, seeded_points INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS predictions (
        id TEXT PRIMARY KEY, user_id TEXT, session_id TEXT, card_type TEXT, question TEXT,
        choice TEXT, choices TEXT, t_submit REAL, t_resolve REAL, rule TEXT, points INTEGER,
        status TEXT, outcome TEXT, awarded INTEGER DEFAULT 0, trace_id TEXT, created REAL);
    """)
    for uid, name, pts in SEEDED:
        c.execute("INSERT OR IGNORE INTO users VALUES (?,?,?)", (uid, name, pts))
    c.commit()
    return c


def ensure_user(user_id: str, name: str) -> None:
    with db() as c:
        c.execute("INSERT OR IGNORE INTO users VALUES (?,?,0)", (user_id, name))


def offered_cards(match: Match, t: float, feat: dict) -> list[dict]:
    end = match.duration
    cards = []
    if t + 60 < end:
        tr = min(t + WINDOW, end)
        m = match.clock(tr)["label"]
        cards.append({
            "card_id": "next_shot", "type": "match_event", "points": 10,
            "question": f"Who takes the next shot before {m}?",
            "choices": ["Home", "Away", "No shot"],
            "t_resolve": tr,
            "rule": "First SHOT event in the Metrica event feed after you lock in, up to the deadline.",
        })
        cards.append({
            "card_id": "more_passes", "type": "tactical", "points": 10,
            "question": f"Who controls the ball: more passes before {m}?",
            "choices": ["Home", "Away", "Level (within 3)"],
            "t_resolve": tr,
            "rule": "Count of PASS events per team between lock-in and the deadline.",
        })
    home_subs_left = 3 - sum(1 for s in match.subs if s.team == "Home" and s.t <= t)
    if home_subs_left > 0 and t + 60 < end:
        tired = [p["player"] for p in feat["teams"]["Home"]["most_tired"][:3]]
        cards.append({
            "card_id": "next_sub_home", "type": "substitution", "points": 25,
            "question": "Who is the next Home player to come off?",
            "choices": tired + ["Someone else", "No more Home subs"],
            "t_resolve": None,
            "rule": "Next Home substitution detected in the tracking data (a player leaves, another appears). Resolves at that moment or at full time.",
        })
    return cards


def submit(match: Match, session_id: str, user_id: str, t: float, card: dict, choice: str, trace_id: str | None) -> dict:
    if choice not in card["choices"]:
        raise ValueError("invalid choice")
    pid = uuid.uuid4().hex[:12]
    row = {
        "id": pid, "user_id": user_id, "session_id": session_id, "card_type": card["card_id"],
        "question": card["question"], "choice": choice, "choices": json.dumps(card["choices"]),
        "t_submit": t, "t_resolve": card["t_resolve"] if card["t_resolve"] is not None else -1, "rule": card["rule"],
        "points": card["points"], "status": "locked", "outcome": None, "awarded": 0, "trace_id": trace_id, "created": time.time(),
    }
    with db() as c:
        c.execute(f"INSERT INTO predictions ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
    return row


def _outcome(match: Match, p: sqlite3.Row, t: float) -> str | None:
    """Return the true outcome if the replay clock has reached the resolution point, else None."""
    t0 = p["t_submit"]
    if p["card_type"] == "next_sub_home":
        nxt = [s for s in match.subs_after(t0, "Home")]
        if nxt and nxt[0].t <= t:
            off = nxt[0].off
            return off if off in json.loads(p["choices"]) else "Someone else"
        if not nxt and t >= match.duration:
            return "No more Home subs"
        return None
    if t < p["t_resolve"]:
        return None
    if p["card_type"] == "next_shot":
        s = match.shots_between(t0, p["t_resolve"])
        return "No shot" if s.empty else str(s.iloc[0]["Team"])
    if p["card_type"] == "more_passes":
        c = match.passes_between(t0, p["t_resolve"])
        return "Level (within 3)" if abs(c["Home"] - c["Away"]) <= 3 else max(c, key=c.get)
    return None


def resolve_due(match: Match, session_id: str, t: float) -> list[dict]:
    """Score every locked prediction in this session whose resolution point the replay has reached."""
    done = []
    with db() as c:
        rows = c.execute("SELECT * FROM predictions WHERE session_id=? AND status='locked'", (session_id,)).fetchall()
        for p in rows:
            out = _outcome(match, p, t)
            if out is None:
                continue
            awarded = p["points"] if out == p["choice"] else 0
            c.execute("UPDATE predictions SET status='resolved', outcome=?, awarded=? WHERE id=?", (out, awarded, p["id"]))
            done.append({**dict(p), "status": "resolved", "outcome": out, "awarded": awarded})
    return done


def user_predictions(session_id: str, user_id: str) -> list[dict]:
    with db() as c:
        rows = c.execute("SELECT * FROM predictions WHERE session_id=? AND user_id=? ORDER BY created DESC", (session_id, user_id)).fetchall()
    return [dict(r) for r in rows]


def leaderboard(session_id: str) -> list[dict]:
    with db() as c:
        rows = c.execute("""
            SELECT u.user_id, u.name, u.seeded_points + COALESCE(SUM(p.awarded), 0) AS points,
                   COUNT(p.id) AS played, u.seeded_points > 0 AS seeded
            FROM users u LEFT JOIN predictions p ON p.user_id = u.user_id AND p.session_id = ?
            WHERE u.seeded_points > 0 OR p.id IS NOT NULL
            GROUP BY u.user_id ORDER BY points DESC""", (session_id,)).fetchall()
    return [dict(r) for r in rows]
