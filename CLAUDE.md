# View: Matchday Voice League

Hackathon build for the Modal "Moment Machine" challenge (Cottage Clásico ’26, 17 Dec 2026, pens down 5:45pm London).

- Build plan and milestones: [docs/PLAN.md](docs/PLAN.md). Follow its implementation order; one working end-to-end loop beats breadth.
- Hackathon rules, judging, data sources, and current Modal + Langfuse API notes: [docs/CONTEXT.md](docs/CONTEXT.md).
- Event repo: https://github.com/malgamves/cottage-classico

## Rules for this repo

- Langfuse is on from the start: every fan interaction is one trace (`app/tracing.py`). New steps get a nested observation with the most specific `as_type`. Use the langfuse 5.x API (`start_as_current_observation`, `propagate_attributes`), never the v2 `langfuse.trace()` API.
- Never commit secrets (`.env`, keys) or raw match data (`data/` is gitignored; `scripts/fetch_data.sh` downloads it).
- Never reveal replay data past the current replay time to the assistant or the prediction UI.
- Fatigue is a proxy estimate, never a medical/injury diagnosis.

## Run

```bash
uv sync
cp .env.example .env   # fill in keys
bash scripts/fetch_data.sh
uv run python scripts/smoke_trace.py      # sends one test trace to Langfuse
uv run uvicorn app.main:app --reload      # http://localhost:8000
uv run modal run modal_app/simulate.py    # parallel scenario test on Modal
```
