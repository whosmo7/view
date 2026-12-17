"""Turn revealed match features into Modal simulation scenarios.

All rate adjustments are simple, documented multipliers so the answer can explain them:
- Opponent entries down a flank rise with the workload drop of our players on that flank.
- Opponent shot rate rises with the workload drop of our back players.
- A substitution resets the replaced player's workload drop to 0 (fresh legs).
"""

from __future__ import annotations

import os

from app.match import Match

HORIZON_MIN = 10
CONVERSION = 0.11   # goals per shot, a common league-wide prior


def _side_drop(players: list[dict], side: str, depth: str | None = None) -> float:
    sel = [p["workload_drop_pct"] for p in players if p["side"] == side and (depth is None or p["depth"] == depth)]
    return max(0.0, sum(sel) / len(sel)) if sel else 0.0


def _rates(feat: dict, team: str, players: list[dict], line_shift_m: float = 0.0) -> tuple[dict, dict]:
    opp = "Away" if team == "Home" else "Home"
    T, O = feat["teams"][team], feat["teams"][opp]
    minutes = max(feat["clock_t"] / 60, 1.0)
    window_min = max(feat["window_s"] / 60, 1.0)
    # Shot rates: match-so-far with a weak prior (1 shot per 10 min).
    team_shot = (T["shots_so_far"] + 1) / (minutes + 10)
    opp_shot = (O["shots_so_far"] + 1) / (minutes + 10)
    back_drop = sum(p["workload_drop_pct"] for p in players if p["depth"] == "back") / max(1, sum(p["depth"] == "back" for p in players))
    front_drop = sum(p["workload_drop_pct"] for p in players if p["depth"] == "front") / max(1, sum(p["depth"] == "front" for p in players))
    opp_shot *= 1 + 0.8 * max(back_drop, 0) / 100
    team_shot *= 1 - 0.5 * max(front_drop, 0) / 100
    # Line height: higher line = more own shots, a bit more exposure.
    team_shot *= 1 + 0.02 * line_shift_m
    opp_shot *= 1 + 0.016 * line_shift_m
    e = T["opponent_final_third_entries"]
    rates = {"team_shot": team_shot, "opp_shot": opp_shot}
    for side in ("left", "centre", "right"):
        base = (e[side] + 0.5) / window_min
        rates[f"opp_entry_{side}"] = base * (1 + 1.5 * _side_drop(players, side) / 100)
    evidence = {"team_shot": T["shots_so_far"] + 1, "opp_shot": O["shots_so_far"] + 1,
                **{f"opp_entry_{s}": e[s] + 1 for s in ("left", "centre", "right")}}
    return {k: round(v, 4) for k, v in rates.items()}, evidence


def build_scenarios(match: Match, t: float, team: str = "Home") -> tuple[dict, list[dict]]:
    feat = match.features(t)
    feat["clock_t"] = t
    T = feat["teams"][team]
    players = T["players"]
    tired = T["most_tired"][:2]
    seed = int(t)
    base = {"horizon_min": HORIZON_MIN, "team": team, "conversion": CONVERSION}

    def scen(name, label, plist, line_shift=0.0, i=0):
        rates, evidence = _rates(feat, team, plist, line_shift)
        return {**base, "name": name, "label": label, "rates": rates, "evidence": evidence, "seed": seed + i}

    out = [scen("current", "Current XI and shape", players)]
    for i, p in enumerate(tired, start=1):
        fresh = [dict(q, workload_drop_pct=0.0) if q["player"] == p["player"] else q for q in players]
        out.append(scen(f"sub-{p['player'].split()[-1]}", f"Sub {p['player']} (fresh legs)", fresh, i=i))
    out.append(scen("line-up-5m", "Push defensive line up 5 m", players, 5.0, i=8))
    out.append(scen("line-down-5m", "Drop defensive line 5 m", players, -5.0, i=9))
    return feat, out


def run_on_modal(scenarios: list[dict]) -> dict:
    """Fan out on Modal. Returns {"ok", "results", "error"} and never raises (the trace shows failures)."""
    try:
        import modal

        fn = modal.Function.from_name(os.getenv("MODAL_APP_NAME", "view-sim"), "simulate_scenario")
        return {"ok": True, "results": list(fn.map(scenarios)), "error": None}
    except Exception as e:
        return {"ok": False, "results": [], "error": f"{type(e).__name__}: {e}"}
