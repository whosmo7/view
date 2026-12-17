"""The matchday assistant. One fan question = one Langfuse trace:

fan-question (agent)                         trace input = question, output = answer
 ├─ match-state       (retriever)  clock, score, recent events revealed at replay time t
 ├─ feature-summary   (span)       workload / shape / entries from tracking up to t
 ├─ route-question    (span)       does this need a forecast? (keyword router, shown in trace)
 ├─ modal-simulation  (tool)       parallel GPU rollouts per scenario (only for forecasts)
 ├─ claude-answer     (generation) model, prompt evidence, tokens   [or rule-based-answer (span)]
 └─ grounding-check   (evaluator)  numbers in the answer must appear in the evidence
scores: grounded (0..1), simulation_completed (bool), answer_source (categorical)
"""

from __future__ import annotations

import json
import os
import re

from app.tracing import langfuse, propagate_attributes, trace_url
from app.match import MATCH_ID, Match
from app.player_stats import busiest_players, player_stats, resolve_players
from app.scenarios import build_scenarios, run_on_modal

MODEL = os.getenv("VIEW_MODEL", "claude-sonnet-5-5")
FORECAST_WORDS = ("should", "will", "change", "sub", "next", "what if", "predict", "likely", "chance", "going to", "risk")

SYSTEM = """You are the matchday assistant in a football watch-along app. The fan follows a replay as if live.
Answer in at most 3 short sentences, spoken style, no markdown.
Use ONLY the evidence JSON. Quote 1-3 concrete numbers from it (minutes, percentages, metres, counts, probabilities).
Players are anonymous: call them by their label, e.g. "Home 7".
"Workload drop" is a fatigue proxy (running rate vs the player's own earlier rate) - never call it an injury or medical fact.
Player event stats compare the last 10 minutes with that player's own earlier rate ("about 3x usual"); use them to explain why a named player looks off, e.g. many more challenges or lost duels than usual. Shirt numbers map to labels, e.g. "number 8" is "Home 8".
Simulation results are estimates from 100,000 rollouts; say "about" and compare scenarios when relevant.
If the evidence cannot answer, say what you can see instead."""


def compact_evidence(match: Match, t: float, team: str, feat: dict, sim: dict | None) -> dict:
    opp = "Away" if team == "Home" else "Home"
    T, O = feat["teams"][team], feat["teams"][opp]

    def slim(players):
        return [{k: p[k] for k in ("player", "workload_drop_pct", "m_per_min_recent", "high_speed_m_recent", "side", "depth")} for p in players]

    ev = {
        "fan_team": team,
        "clock": match.clock(t)["label"],
        "score": match.score(t),
        "recent_events": match.recent_events(t, 6),
        "window_minutes": round(feat["window_s"] / 60, 1),
        "note": feat["note"],
        team: {
            "attacking_towards": T["attacking"],
            "width_m": T["width_m"],
            "defensive_line_m_from_goal": T["defensive_line_m_from_goal"],
            "opponent_entries_into_our_final_third_by_channel": T["opponent_final_third_entries"],
            "most_tired": slim(T["most_tired"]),
            "passes_in_window": T["passes_in_window"],
            "shots_so_far": T["shots_so_far"],
        },
        opp: {
            "width_m": O["width_m"],
            "most_tired": slim(O["most_tired"]),
            "passes_in_window": O["passes_in_window"],
            "shots_so_far": O["shots_so_far"],
        },
    }
    if sim and sim.get("results"):
        ev["simulation_next_10_min"] = [
            {"scenario": r["label"], "p_we_shoot": r["p_team_shot"], "p_they_shoot": r["p_opp_shot"],
             "p_we_score": r["p_team_goal"], "p_they_score": r["p_opp_goal"],
             "expected_opponent_entries": r["opp_entries_expected"]}
            for r in sim["results"]
        ]
    return ev


def rule_based_answer(ev: dict) -> str:
    team = ev["fan_team"]
    T = ev[team]
    tired = T["most_tired"][0] if T["most_tired"] else None
    entries = T["opponent_entries_into_our_final_third_by_channel"]
    side = max(entries, key=entries.get)
    parts = [f"At {ev['clock']} it's {ev['score']['Home']}-{ev['score']['Away']}."]
    for p in ev.get("named_players") or []:
        if p and p.get("on_pitch") and p["standouts"]:
            parts.append(f"{p['player']}: " + "; ".join(p["standouts"]) + ".")
        elif p and p.get("on_pitch"):
            parts.append(f"{p['player']} looks close to his usual numbers over the last 10 minutes.")
        elif p:
            parts.append(f"{p['player']} isn't on the pitch right now.")
    if tired:
        parts.append(f"{tired['player']} has the biggest workload drop, {tired['workload_drop_pct']}% below their earlier running rate.")
    parts.append(f"The opponent got into our final third most on the {side} ({entries[side]} times in {ev['window_minutes']} minutes).")
    sims = ev.get("simulation_next_10_min")
    if sims:
        best = min(sims, key=lambda s: s["p_they_score"])
        parts.append(f"Best option in the simulation: {best['scenario']}, about {round(best['p_they_score'] * 100)}% chance they score in 10 minutes.")
    return " ".join(parts)


def claude_answer(question: str, ev: dict) -> tuple[str, dict]:
    import anthropic

    client = anthropic.Anthropic(base_url=os.getenv("VIEW_ANTHROPIC_BASE_URL", "https://api.anthropic.com"))
    msg = client.messages.create(
        model=MODEL, max_tokens=250, system=SYSTEM,
        messages=[{"role": "user", "content": f"Fan question: {question}\n\nEvidence JSON:\n{json.dumps(ev)}"}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    return text, {"input": msg.usage.input_tokens, "output": msg.usage.output_tokens}


def grounding(answer: str, ev: dict) -> tuple[float, list[str]]:
    """Share of numbers in the answer that appear in the evidence (percent/probability forms accepted)."""
    blob = json.dumps(ev)
    nums = re.findall(r"\d+(?:\.\d+)?", answer.replace("'", " "))
    if not nums:
        return 0.0, []
    evidence_nums = set(re.findall(r"\d+(?:\.\d+)?", blob))
    evidence_vals = {float(n) for n in evidence_nums}
    missing = []
    for n in nums:
        v = float(n)
        ok = n in evidence_nums or any(abs(v - e) < 0.6 or abs(v - e * 100) < 0.6 for e in evidence_vals)
        if not ok:
            missing.append(n)
    return round(1 - len(missing) / len(nums), 2), missing


def ask(match: Match, question: str, t: float, user_id: str, session_id: str, team: str = "Home") -> dict:
    with langfuse.start_as_current_observation(
        as_type="agent", name="fan-question", input={"question": question, "replay_clock": match.clock(t)["label"]}
    ) as root, propagate_attributes(
        user_id=user_id, session_id=session_id, trace_name="fan-question", tags=["ask", MATCH_ID],
        metadata={"match_id": MATCH_ID, "replay_t": str(round(t, 1)), "fan_team": team},
    ):
        with langfuse.start_as_current_observation(as_type="retriever", name="match-state", input={"replay_t": t}) as o:
            state = {"clock": match.clock(t), "score": match.score(t), "recent_events": match.recent_events(t, 6)}
            o.update(output=state, metadata={"boundary": "only events/frames finished by replay_t"})

        with langfuse.start_as_current_observation(as_type="span", name="feature-summary", input={"replay_t": t, "window_s": 600}) as o:
            feat, scenarios = build_scenarios(match, t, team)
            o.update(output={k: v for k, v in feat["teams"][team].items() if k != "players"})

        with langfuse.start_as_current_observation(as_type="retriever", name="player-stats", input={"question": question, "replay_t": t}) as o:
            named = resolve_players(match, question)
            players = {
                "named_players": [player_stats(match, lbl, t) for lbl in named],
                "standing_out": {"Home": busiest_players(match, t, "Home"), "Away": busiest_players(match, t, "Away")} if not named else None,
            }
            o.update(output=players, metadata={"resolved": named})

        with langfuse.start_as_current_observation(as_type="span", name="route-question", input={"question": question}) as o:
            needs_sim = any(w in question.lower() for w in FORECAST_WORDS)
            o.update(output={"needs_forecast": needs_sim, "rule": "keyword match on forecast words"})

        sim = None
        if needs_sim:
            with langfuse.start_as_current_observation(
                as_type="tool", name="modal-simulation",
                input={"scenarios": scenarios, "fan_out": len(scenarios), "function": "view-sim/simulate_scenario.map"},
            ) as o:
                sim = run_on_modal(scenarios)
                o.update(output=sim, level="DEFAULT" if sim["ok"] else "WARNING", status_message=sim["error"])
            langfuse.score_current_trace(name="simulation_completed", value=sim["ok"], data_type="BOOLEAN")

        ev = compact_evidence(match, t, team, feat, sim)
        if players["named_players"]:
            ev["named_players"] = players["named_players"]
        else:
            ev["players_standing_out_last_10_min"] = players["standing_out"]
        source = "claude"
        if os.getenv("ANTHROPIC_API_KEY"):
            with langfuse.start_as_current_observation(
                as_type="generation", name="claude-answer", model=MODEL,
                input=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}, {"role": "evidence", "content": ev}],
                model_parameters={"max_tokens": 250},
            ) as g:
                try:
                    answer, usage = claude_answer(question, ev)
                    g.update(output=answer, usage_details=usage)
                except Exception as e:
                    g.update(level="ERROR", status_message=f"{type(e).__name__}: {e}")
                    answer, source = rule_based_answer(ev), "rules-fallback"
        else:
            source = "rules"
        if source != "claude":
            with langfuse.start_as_current_observation(as_type="span", name="rule-based-answer", input=ev) as o:
                answer = rule_based_answer(ev)
                o.update(output=answer, metadata={"reason": "no ANTHROPIC_API_KEY" if source == "rules" else "Claude call failed"})

        with langfuse.start_as_current_observation(as_type="evaluator", name="grounding-check", input={"answer": answer}) as o:
            g_score, missing = grounding(answer, ev)
            o.update(output={"grounded": g_score, "numbers_not_in_evidence": missing})
        langfuse.score_current_trace(name="grounded", value=g_score, data_type="NUMERIC",
                                     comment="share of numbers in the answer found in the evidence")
        langfuse.score_current_trace(name="answer_source", value=source, data_type="CATEGORICAL")
        root.update(output={"answer": answer})
        trace_id = langfuse.get_current_trace_id()

    return {"answer": answer, "evidence": ev, "simulation": sim, "answer_source": source,
            "grounded": g_score, "trace_id": trace_id, "trace_url": trace_url(trace_id)}


def simulate(match: Match, t: float, user_id: str, session_id: str, team: str = "Home") -> dict:
    """The 'Run futures' button: a trace of its own around the Modal fan-out."""
    with langfuse.start_as_current_observation(
        as_type="agent", name="what-if-simulation", input={"replay_clock": match.clock(t)["label"], "team": team}
    ) as root, propagate_attributes(
        user_id=user_id, session_id=session_id, trace_name="what-if-simulation", tags=["simulate", MATCH_ID],
        metadata={"match_id": MATCH_ID, "replay_t": str(round(t, 1))},
    ):
        with langfuse.start_as_current_observation(as_type="span", name="feature-summary", input={"replay_t": t}) as o:
            feat, scenarios = build_scenarios(match, t, team)
            o.update(output={"scenarios": scenarios})
        with langfuse.start_as_current_observation(
            as_type="tool", name="modal-simulation", input={"fan_out": len(scenarios), "function": "view-sim/simulate_scenario.map"}
        ) as o:
            sim = run_on_modal(scenarios)
            o.update(output=sim, level="DEFAULT" if sim["ok"] else "WARNING", status_message=sim["error"])
        langfuse.score_current_trace(name="simulation_completed", value=sim["ok"], data_type="BOOLEAN")
        root.update(output={"ok": sim["ok"], "n": len(sim["results"])})
        trace_id = langfuse.get_current_trace_id()
    return {**sim, "trace_id": trace_id, "trace_url": trace_url(trace_id)}


def custom_what_if(match: Match, code: str, t: float, user_id: str, session_id: str, team: str = "Home") -> dict:
    """Fan-written scenario code, executed in an isolated Modal Sandbox (modal_app/sandbox.py)."""
    from modal_app.sandbox import run_what_if

    with langfuse.start_as_current_observation(
        as_type="agent", name="custom-what-if", input={"code": code, "replay_clock": match.clock(t)["label"]}
    ) as root, propagate_attributes(
        user_id=user_id, session_id=session_id, trace_name="custom-what-if", tags=["sandbox", MATCH_ID],
        metadata={"match_id": MATCH_ID, "replay_t": str(round(t, 1))},
    ):
        with langfuse.start_as_current_observation(as_type="span", name="build-base-scenario", input={"replay_t": t}) as o:
            feat, scenarios = build_scenarios(match, t, team)
            base = scenarios[0]
            players = [{k: p[k] for k in ("player", "workload_drop_pct", "side", "depth", "minutes_played")}
                       for p in feat["teams"][team]["players"]]
            o.update(output={"rates": base["rates"], "players": players})
        with langfuse.start_as_current_observation(
            as_type="tool", name="modal-sandbox",
            input={"code": code, "isolation": {"block_network": True, "secrets": "none", "cpu": 1, "memory_mb": 1024, "timeout_s": 60}},
        ) as o:
            res = run_what_if(code, base, players, match.clock(t)["minute"])
            o.update(output=res, level="DEFAULT" if res.get("ok") else "WARNING",
                     status_message=None if res.get("ok") else res.get("error"),
                     metadata={"sandbox_id": res.get("sandbox_id")})
        langfuse.score_current_trace(name="sandbox_ok", value=bool(res.get("ok")), data_type="BOOLEAN",
                                     comment=None if res.get("ok") else f"{res.get('stage')}: {res.get('error')}")
        root.update(output={k: res.get(k) for k in ("ok", "baseline", "custom", "error")})
        trace_id = langfuse.get_current_trace_id()
    return {**res, "base_rates": base["rates"], "trace_id": trace_id, "trace_url": trace_url(trace_id)}
