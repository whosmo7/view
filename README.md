# View: Matchday Voice League

Follow a football match replay as if it were live, ask a voice/text assistant what's happening
("Who looks tired?", "Why is our left side exposed?"), get answers grounded in the match data,
see parallel "what if?" futures simulated on **Modal** GPUs, make predictions, and climb a
mini-league with friends. Every fan interaction is traced end to end in **Langfuse**.

Built solo at **Cottage Clásico ’26 Hack Night** (Craven Cottage, 17 Dec 2026) for the
Modal *Moment Machine* challenge and the Langfuse *best traced agent* prize.
Event kit: https://github.com/malgamves/cottage-classico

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
| `app/main.py` | FastAPI: `/api/ask` = one trace with match-state, features, Modal simulation, Claude answer, scores |
| `modal_app/simulate.py` | One scenario per call on a GPU, fanned out with `.map()` |
| `scripts/fetch_data.sh` | Downloads the Metrica sample match |
| `scripts/smoke_trace.py` | Sends a real trace through `/api/ask` |

## Status

- [x] Repo, plan, context, Langfuse tracing on the ask path from day one
- [x] Modal parallel simulation function (toy model)
- [ ] M1 Replay from Metrica data with a hard replay boundary
- [ ] M2 Real features → Modal scenarios
- [ ] M3 Claude answer + voice
- [ ] M4 Prediction cards, scoring, leaderboard (traced + scored)
- [ ] M5 Demo polish

## Data

Match data: [Metrica Sports sample data](https://github.com/metrica-sports/sample-data), anonymised
(players shown as "Home 7", "Away 11"). Downloaded at setup time, not redistributed here.
Fatigue figures are workload proxies, not medical assessments.
