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
import re
import sqlite3
import time
import uuid
from pathlib import Path

from app.match import Match, _label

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
            "rule": "Settled by the first shot in the match after you lock in.",
        })
        cards.append({
            "card_id": "more_passes", "type": "tactical", "points": 10,
            "question": f"Who controls the ball: more passes before {m}?",
            "choices": ["Home", "Away", "Level (within 3)"],
            "t_resolve": tr,
            "rule": "Settled by counting each team's passes until the deadline.",
        })
    home_subs_left = 3 - sum(1 for s in match.subs if s.team == "Home" and s.t <= t)
    if home_subs_left > 0 and t + 60 < end:
        tired = [p["player"] for p in feat["teams"]["Home"]["most_tired"][:3]]
        cards.append({
            "card_id": "next_sub_home", "type": "substitution", "points": 25,
            "question": "Who is the next Home player to come off?",
            "choices": tired + ["Someone else", "No more Home subs"],
            "t_resolve": None,
            "rule": "Settled the moment Home make their next change, or at full time.",
        })
    return cards


# ---------- free predictions: the fan says it, we turn it into something the data can settle ----------
def _team(text: str) -> str | None:
    h, a = re.search(r"\bhome\b", text), re.search(r"\baway\b", text)
    if h and (not a or h.start() < a.start()):
        return "Home"
    return "Away" if a else None


def _deadline(match: Match, t: float, text: str) -> tuple[float, str]:
    m = re.search(r"(?:next|in|within)\s+(\d{1,2})\s*(?:min|minutes|mins|')", text)
    if m:
        tr = min(t + int(m.group(1)) * 60, match.duration)
    elif "half time" in text or "half-time" in text or "halftime" in text:
        tr = match.half_time if t < match.half_time else match.duration
    elif "full time" in text or "end" in text or "final" in text or "win" in text:
        tr = match.duration
    else:
        b = re.search(r"(?:before|by)\s+(\d{1,2})", text)
        tr = min(int(b.group(1)) * 60, match.duration) if b else min(t + WINDOW, match.duration)
    if tr <= t + 30:
        raise ValueError("that deadline has already passed in the replay")
    return tr, "full time" if tr >= match.duration else match.clock(tr)["label"]


def parse_free(match: Match, t: float, raw: str) -> tuple[dict, str]:
    """Map the fan's own words to a card + choice the Metrica data can settle. Raise ValueError if we can't."""
    text = raw.lower().strip()
    team = _team(text)
    player = re.search(r"\b(home|away)\s*(\d{1,2})\b", text)
    rule_tail = " Settled from the real match events; nothing after you lock in is visible to the app."
    if re.search(r"\b(sub|subbed|substitut\w*|comes? off|taken off|replaced)\b", text):
        if not player or player.group(1) != "home":
            raise ValueError("say which Home player comes off, e.g. 'Home 7 comes off next'")
        who = f"Home {player.group(2)}"
        return ({"card_id": "next_sub_home", "type": "substitution", "points": 25, "question": f"{who} is the next Home player off",
                 "choices": [who, "Someone else", "No more Home subs"], "t_resolve": None,
                 "rule": "Settled the moment Home make their next change, or at full time." + rule_tail}, who)
    if re.search(r"\b(\d)\s*[-–]\s*(\d)\b", text) and re.search(r"\b(final|full time|end|finish)", text):
        h, a = re.search(r"\b(\d)\s*[-–]\s*(\d)\b", text).groups()
        pick = f"{h}–{a}"
        return ({"card_id": "final_score", "type": "match_event", "points": 40, "question": f"It finishes Home {h}–{a} Away",
                 "choices": [pick, "Another score"], "t_resolve": match.duration,
                 "rule": "Settled at full time." + rule_tail}, pick)
    if re.search(r"\b(win|wins|winning)\b", text) and team:
        return ({"card_id": "winner", "type": "match_event", "points": 15, "question": f"{team} win the match",
                 "choices": ["Home", "Away", "Draw"], "t_resolve": match.duration, "rule": "Settled at full time." + rule_tail}, team)
    tr, label = _deadline(match, t, text)
    if re.search(r"\b(score|scores|goal|goals|net)\b", text):
        no = re.search(r"\b(no goal|no goals|nobody|no one|won't score|wont score)\b", text)
        pick = "No goal" if no else (team or "Either team")
        q = "No goal" if no else f"{team or 'Someone'} scores"
        return ({"card_id": "goal", "type": "match_event", "points": 30, "question": f"{q} before {label}",
                 "choices": ["Home", "Away", "Either team", "No goal"], "t_resolve": tr,
                 "rule": f"Settled by the first goal before {label}." + rule_tail}, pick)
    if re.search(r"\b(card|booked|booking|yellow)\b", text):
        pick = team or "Either team"
        return ({"card_id": "card", "type": "match_event", "points": 15, "question": f"{'A' if not team else team} player is booked before {label}",
                 "choices": ["Home", "Away", "Either team", "No card"], "t_resolve": tr,
                 "rule": f"Settled by the first card before {label}." + rule_tail}, pick)
    if re.search(r"\b(pass|passes|possession|control|dominate)\b", text) and team:
        return ({"card_id": "more_passes", "type": "tactical", "points": 10, "question": f"{team} make more passes before {label}",
                 "choices": ["Home", "Away", "Level (within 3)"], "t_resolve": tr,
                 "rule": "Settled by counting each team's passes until the deadline." + rule_tail}, team)
    if re.search(r"\b(shot|shoot|shoots|attempt|chance)\b", text):
        if player:
            who = f"{player.group(1).title()} {player.group(2)}"
            return ({"card_id": "player_shot", "type": "match_event", "points": 20, "question": f"{who} has a shot before {label}",
                     "choices": [who, "No"], "t_resolve": tr, "rule": f"Settled by the shots before {label}." + rule_tail}, who)
        pick = team or "No shot"
        return ({"card_id": "next_shot", "type": "match_event", "points": 10, "question": f"{team or 'Nobody'} takes the next shot before {label}",
                 "choices": ["Home", "Away", "No shot"], "t_resolve": tr,
                 "rule": "Settled by the first shot in the match after you lock in." + rule_tail}, pick)
    raise ValueError("I can settle goals, shots, cards, passes, subs, the winner or the final score. Try 'Home score in the next 10 minutes'.")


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
    if p["card_type"] == "goal":
        s = match.shots_between(t0, p["t_resolve"])
        g = s[s["Subtype"].fillna("").str.contains("GOAL")] if not s.empty else s
        if g.empty:
            return "No goal"
        return str(g.iloc[0]["Team"]) if p["choice"] != "Either team" else "Either team"
    if p["card_type"] == "player_shot":
        s = match.shots_between(t0, p["t_resolve"])
        who = p["choice"]
        return who if any(isinstance(r["From"], str) and _label(r["Team"], r["From"]) == who for _, r in s.iterrows()) else "No"
    if p["card_type"] == "card":
        ev = match.events
        c = ev[(ev["Type"] == "CARD") & (ev["Start Time [s]"] > t0) & (ev["Start Time [s]"] <= p["t_resolve"])]
        if c.empty:
            return "No card"
        return str(c.iloc[0]["Team"]) if p["choice"] != "Either team" else "Either team"
    if p["card_type"] == "winner":
        sc = match.score(match.duration)
        return "Draw" if sc["Home"] == sc["Away"] else max(sc, key=sc.get)
    if p["card_type"] == "final_score":
        sc = match.score(match.duration)
        fin = f"{sc['Home']}–{sc['Away']}"
        return fin if fin == p["choice"] else "Another score"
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


# ---------- odds: price a free prediction on Modal before the fan locks it ----------
def price(match: Match, t: float, card: dict, choice: str) -> dict:
    """Probability the prediction lands, from Modal GPU rollouts of the rest of the window. Never raises."""
    from app.scenarios import build_scenarios, run_on_modal

    kind = card["card_id"]
    end = card["t_resolve"] if card["t_resolve"] else match.duration
    horizon = max(1, min(50, round((end - t) / 60)))
    sim_kinds = {"goal", "next_shot", "player_shot", "winner", "final_score"}
    p, source, sim = None, "estimate", None
    if kind in sim_kinds:
        _, scen = build_scenarios(match, t, "Home")
        base = {**scen[0], "horizon_min": horizon, "name": "odds", "label": card["question"]}
        r = run_on_modal([base])
        if r["ok"]:
            sim = r["results"][0]
            source = "modal"
            hg, ag, hs, as_ = sim["p_team_goal"], sim["p_opp_goal"], sim["p_team_shot"], sim["p_opp_shot"]
            sc = match.score(t)
            if kind == "goal":
                p = {"Home": hg, "Away": ag, "Either team": 1 - (1 - hg) * (1 - ag), "No goal": (1 - hg) * (1 - ag)}[choice]
            elif kind == "next_shot":
                none = (1 - hs) * (1 - as_)
                share = hs / (hs + as_) if hs + as_ else 0.5
                p = {"Home": (1 - none) * share, "Away": (1 - none) * (1 - share), "No shot": none}[choice]
            elif kind == "player_shot":
                p = hs * 0.18          # roughly one outfield player's share of his team's shots
            elif kind in ("winner", "final_score"):
                lead = sc["Home"] - sc["Away"]
                # chance each side scores at least once more; a second goal is rarer still
                hold = (1 - hg) * (1 - ag)
                if kind == "final_score":
                    h, a = (int(x) for x in choice.split("–"))
                    dh, da = h - sc["Home"], a - sc["Away"]
                    if dh < 0 or da < 0:
                        p = 0.0
                    else:
                        p = (hold if dh == 0 and da == 0 else (hg ** dh) * (ag ** da) * (1 - hg) * (1 - ag))
                else:
                    home_w = (1 if lead > 0 else 0) * (1 - ag ** max(1, lead)) + (hg * (1 - ag) if lead == 0 else 0) + (hg ** (1 - lead) * (1 - ag) if lead < 0 else 0)
                    away_w = (1 if lead < 0 else 0) * (1 - hg ** max(1, -lead)) + (ag * (1 - hg) if lead == 0 else 0) + (ag ** (1 + lead) * (1 - hg) if lead > 0 else 0)
                    p = {"Home": home_w, "Away": away_w, "Draw": max(0.0, 1 - home_w - away_w)}[choice]
    if p is None:   # not something the shot/goal simulator models: a plain base-rate estimate
        p = {"card": 1 - 0.97 ** horizon if choice != "No card" else 0.97 ** horizon,
             "more_passes": 0.42 if choice != "Level (within 3)" else 0.16,
             "next_sub_home": 0.3}.get(kind, 0.3)
    p = max(0.01, min(0.97, p))
    points = int(max(5, min(150, round(10 / p))))
    return {"p": round(p, 3), "points": points, "source": source, "horizon_min": horizon, "sim": sim}
