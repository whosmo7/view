"""Per-player event stats: the last 10 replay minutes against the player's own earlier rate.

Answers questions like "why is number 8 struggling?" with "4 challenges in 10 minutes,
about 3x his usual rate, and he lost 3 of them". Only events finished by replay time t count.

Metrica shirt numbers are unique across both teams (Home 1-14, Away 15-28), so "number 8"
always resolves to one player.
"""

from __future__ import annotations

import re

import pandas as pd

from app.match import Match

WINDOW_S = 600.0
MIN_BASE = 2.0   # events per 10 min needed before quoting "x usual"

# Category -> predicate on (Type, Subtype). Subtypes are upper-case strings or "".
CATEGORIES = {
    "challenges": lambda ty, st: ty == "CHALLENGE",
    "challenges_lost": lambda ty, st: ty == "CHALLENGE" and st.endswith("-LOST"),
    "tackles": lambda ty, st: ty == "CHALLENGE" and st.startswith("TACKLE"),
    "aerial_duels": lambda ty, st: ty == "CHALLENGE" and st.startswith("AERIAL"),
    "fouls_committed": lambda ty, st: ty == "CHALLENGE" and "FAULT-LOST" in st,
    "fouls_won": lambda ty, st: ty == "FAULT RECEIVED" or (ty == "CHALLENGE" and "FAULT-WON" in st),
    "passes": lambda ty, st: ty == "PASS",
    "ball_lost": lambda ty, st: ty == "BALL LOST",
    "recoveries": lambda ty, st: ty == "RECOVERY",
    "shots": lambda ty, st: ty == "SHOT",
}


def _label(team: str, pid: str) -> str:
    return f"{team} {pid.replace('Player', '')}"


def resolve_players(match: Match, question: str) -> list[str]:
    """'number 8', 'no. 21', '#8', 'Home 8', 'player 8' -> ['Home 8']."""
    nums = re.findall(r"(?:number|no\.?|num|#|player|home|away|shirt)\s*(\d{1,2})\b", question, flags=re.I)
    out = []
    for n in nums:
        pid = f"Player{int(n)}"
        for team in ("Home", "Away"):
            if pid in match.ids[team]:
                out.append(_label(team, pid))
    return list(dict.fromkeys(out))


def _on_pitch_minutes(match: Match, team: str, pid: str, t0: float, t1: float) -> float:
    import numpy as np

    j = match.ids[team].index(pid)
    i0, i1 = match._idx(t0), match._idx(t1)
    on = ~np.isnan(match.pos[team][i0: i1 + 1, j, 0])
    return float(on.sum() * (match.t[1] - match.t[0]) / 60)


def player_stats(match: Match, label: str, t: float, window: float = WINDOW_S) -> dict | None:
    team, num = label.split()
    pid = f"Player{num}"
    if pid not in match.ids[team]:
        return None
    ev = match.revealed_events(t)
    ev = ev[(ev["From"] == pid)]
    sub = ev["Subtype"].fillna("").astype(str).str.upper()
    ty = ev["Type"].astype(str)
    w0 = max(0.0, t - window)
    recent_mask = ev["Start Time [s]"] > w0
    mins_recent = _on_pitch_minutes(match, team, pid, w0, t)
    mins_before = _on_pitch_minutes(match, team, pid, 0.0, w0)
    if mins_recent < 1:
        return {"player": label, "on_pitch": False, "note": "Not on the pitch in the last 10 minutes."}

    stats = {}
    for name, pred in CATEGORIES.items():
        hits = pd.Series([pred(a, b) for a, b in zip(ty, sub)], index=ev.index, dtype=bool)
        recent = int((hits & recent_mask).sum())
        before = int((hits & ~recent_mask).sum())
        per10_recent = recent / mins_recent * 10
        per10_before = before / mins_before * 10 if mins_before >= 10 else None
        # A multiplier on a tiny baseline exaggerates (1 pass -> "11x usual"), so only give
        # one when the player's usual rate is at least MIN_BASE events per 10 minutes.
        ratio = round(per10_recent / per10_before, 1) if per10_before and per10_before >= MIN_BASE else None
        stats[name] = {
            "last_10_min": recent,
            "usual_per_10_min": round(per10_before, 1) if per10_before is not None else None,
            "times_usual": ratio,
        }
    def jump(v):   # how unusual is the last 10 minutes?
        if v["times_usual"] is not None:
            return v["times_usual"] if v["last_10_min"] >= 2 and v["times_usual"] >= 1.8 else 0
        u = v["usual_per_10_min"]
        return 1.8 if u is not None and v["last_10_min"] >= 3 and v["last_10_min"] >= u + 2 else 0

    def describe(k, v):
        if v["times_usual"] is not None:
            return f"{k}: {v['last_10_min']} in the last 10 min, about {v['times_usual']}x usual"
        return f"{k}: {v['last_10_min']} in the last 10 min, usually about {v['usual_per_10_min']}"

    standouts = sorted([(k, v) for k, v in stats.items() if jump(v)], key=lambda kv: -jump(kv[1]))[:3]
    return {
        "player": label,
        "on_pitch": True,
        "minutes_on_pitch": round(mins_recent + mins_before, 1),
        "window_minutes": round(mins_recent, 1),
        "events": stats,
        "standouts": [describe(k, v) for k, v in standouts],
        "note": "Counts come from the Metrica event feed; 'usual' is this player's own rate per 10 minutes earlier in the match. No multiplier is given when the usual rate is below 2 per 10 minutes.",
    }


def busiest_players(match: Match, t: float, team: str, n: int = 3) -> list[dict]:
    """Players whose recent event involvement changed most, for questions that name nobody."""
    out = []
    for pid in match.ids[team]:
        s = player_stats(match, _label(team, pid), t)
        if s and s.get("on_pitch") and s["standouts"]:
            out.append({"player": s["player"], "standouts": s["standouts"]})
    return out[:n]
