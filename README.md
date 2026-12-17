# View: Matchday Voice League

Follow a football match replay as if it were live, ask a voice/text assistant what's happening
("Who looks tired?", "Why is our left side exposed?"), get answers grounded in the match data,
see parallel "what if?" futures simulated on **Modal** GPUs, make predictions, and climb a
mini-league with friends. Every fan interaction is traced end to end in **Langfuse**.

Built solo at **Cottage Clásico ’26 Hack Night** (Craven Cottage, 17 Dec 2026) for the
Modal *Moment Machine* challenge and the Langfuse *best traced agent* prize.
Event kit: https://github.com/malgamves/cottage-classico

**Live demo:** https://whosmo7--view-web-web.us-east.modal.run (start at 25': add `/?t=1500`)

- Plan and milestones: [docs/PLAN.md](docs/PLAN.md)
- Hackathon, Modal and Langfuse context: [docs/CONTEXT.md](docs/CONTEXT.md)

## The loop

match replay → fan question → data-grounded answer → Modal simulation → prediction → score/leaderboard → Langfuse trace

## Quick start

```bash
uv sync
cp .env.example .env              # Langfuse + Anthropic keys
bash scripts/fetch_data.sh        # Metrica Sample_Game_1 into data/ (not committed)
uv run modal setup                # once
uv run modal deploy modal_app/simulate.py
uv run python scripts/smoke_trace.py   # one traced question, prints the Langfuse trace URL
uv run uvicorn app.main:app --reload
```

## Layout

| Path | What |
|---|---|
| `app/tracing.py` | Langfuse client (langfuse 5.x), loaded before anything else |
| `app/match.py` | Metrica loader, replay boundary, workload/shape features, resolution helpers |
| `app/scenarios.py` | Features → transparent scenario rates → Modal fan-out |
| `app/agent.py` | The assistant: one Langfuse trace per question (retriever, tool, generation, evaluator) |
| `app/league.py` | Prediction cards, scoring, SQLite mini-league |
| `app/main.py` | FastAPI: replay sessions, ask, simulate, predict; traces prediction submit/resolve |
| `app/static/index.html` | One-screen UI: pitch, ask (voice + text), Modal futures, cards, league |
| `modal_app/simulate.py` | One scenario per call on a GPU, fanned out with `.map()` |
| `modal_app/web.py` | Serves the whole app on Modal (`modal deploy modal_app/web.py`, keys from the `view-secrets` Modal Secret) |
| `modal_app/sandbox.py` | Fan-written `what_if()` code + rollouts in a throwaway, network-blocked Modal Sandbox |
| `scripts/fetch_data.sh` | Downloads the Metrica sample match |
| `scripts/smoke_trace.py` | Sends a real trace through `/api/ask` |

## Status

- [x] M1 Replay of Metrica Sample_Game_1 with a server-owned clock and a hard replay boundary
- [x] M2 Workload (fatigue proxy), shape and entry features → 5 scenarios × 100k rollouts on Modal T4 GPUs via `.map()`
- [x] M3 Assistant (Claude, with a rule-based fallback) + voice in/out, traced in Langfuse with a grounding evaluator
- [x] M4 Three data-resolvable prediction cards, scoring, seeded mini-league, traced and scored
- [x] Stretch: fan-written what-if code runs in an isolated Modal Sandbox (no network, no secrets, 1 CPU, 60 s), traced as `custom-what-if`
- [ ] M5 Demo polish

## Demo path

Open `http://localhost:8000/?t=1500` (starts the replay at 25'):
1. Ask "Which side are we exposed on?" then "Should the manager make a change?" (runs Modal).
2. Lock "Who is the next Home player to come off?" on the most tired player.
3. Press +5′ twice: Home 1 comes off at 31′, the card resolves and the league updates.
4. In "Your own what-if", run a preset in the Modal Sandbox; then run "Try to escape the sandbox" to show the network is blocked.
5. Open the Langfuse trace link under the answer.

## Data

Match data: [Metrica Sports sample data](https://github.com/metrica-sports/sample-data), anonymised
(players shown as "Home 7", "Away 11"). Downloaded at setup time, not redistributed here.
Fatigue figures are workload proxies, not medical assessments.
