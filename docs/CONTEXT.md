# Context: Cottage Clásico ’26 Hack Night, Modal and Langfuse

Reference material for whoever (human or coding agent) works on **View / Matchday Voice League**.
The build plan itself is in [PLAN.md](PLAN.md). Collected on 17 December 2026.

## The hackathon

- **Event repo (kit, data sources, challenge setup):** https://github.com/malgamves/cottage-classico
  - Data source list for agents: https://github.com/malgamves/cottage-classico/blob/main/data/sources.csv
  - Kickoff slides: `kickoff() welcome deck - slides 1-17.pdf` in that repo
- **Event:** Cottage Clásico ’26, EA Sports FC27 Competition + Hack Night, Craven Cottage (Fulham Pier), Thursday 17 December 2026.
- **Format:** solo build, one challenge per table. Submit **one link** (repo or live URL) through the form in the Luma email.

### Timeline (London time)

| Time | What happens |
|---|---|
| 2:45pm | Hacking starts |
| 5:15pm | 30 minutes to go |
| **5:45pm** | **Pens down / submission deadline**, judges come to the table |
| 6:30pm | Winners and prizes |

### Judging

Two minutes per builder: show it working, no slides. Every challenge uses the same four questions:

1. Does it work?
2. Is it matchday?
3. Is the tech used well?
4. Is it creative?

The partner's wish breaks a tie.

### Our challenge: 2. The Moment Machine, set by Modal

> Build live models on Modal that explain fatigue, injury risk and tactics as the game unfolds, as a simulator or a live feed.

- **Build on:** Modal, for live models on serverless GPUs.
- **Prize:** PS5 for the winner; $300 Modal credits for every builder.
- **Modal's wish (tie-breaker):** the best use of Modal's **serverless GPUs and Sandboxes**.
- **Setup:** claim credits at https://modal-com.notion.site/kickoff, then `pip install modal` and `modal setup`.

### Cross-table prizes we are also targeting

- **Best traced agent (Langfuse):** judged at every table. Prize: tickets to Tottenham v Fulham, Wed 6 January.
- (Best use of ClickHouse also exists: out of scope unless the core loop is done.)

### Data sources the kit recommends for Modal

| Source | What | Access |
|---|---|---|
| [Metrica Sports sample data](https://github.com/metrica-sports/sample-data) | Anonymised matches, tracking + events on one timeline. **Our primary source.** | GitHub |
| [SkillCorner open data](https://github.com/SkillCorner/opendata) | Broadcast tracking, 10 A-League matches 2024/25 + season physical aggregates | GitHub, MIT |
| [StatsBomb open data](https://github.com/statsbomb/open-data) | Events/lineups, some 360 freeze frames. Not continuous tracking. | Non-commercial user agreement |

Metrica Sample_Game_1 files (downloaded by `scripts/fetch_data.sh`, never committed):

- `Sample_Game_1_RawEventsData.csv` (~140 KB)
- `Sample_Game_1_RawTrackingData_Home_Team.csv` (~33 MB, 25 fps)
- `Sample_Game_1_RawTrackingData_Away_Team.csv` (~33 MB)

Coordinates are normalised 0..1; the pitch is 105 x 68 m unless metadata says otherwise.

## Modal notes (modal 1.7.x)

- Install/auth: `uv add modal` then `uv run modal setup` (or `modal token set`).
- Docs: https://modal.com/docs
  - Parallel fan-out with `.map()`: https://modal.com/docs/guide/scale
  - GPUs (`gpu="T4"`, `"L4"`, `"A10G"`, `"A100"`, `"H100"`...): https://modal.com/docs/guide/gpu
  - Sandboxes (isolated, dynamically defined code): https://modal.com/docs/guide/sandboxes
  - Environments: https://modal.com/docs/guide/environments
  - Secrets: https://modal.com/docs/guide/secrets
- Pattern used here (`modal_app/simulate.py`):
  - `app = modal.App("view-sim")`, an `@app.function(gpu=..., secrets=[...])` that runs **one** scenario.
  - Fan-out: `simulate_scenario.map(list_of_scenarios)` from a local entrypoint, or from the backend via
    `modal.Function.from_name("view-sim", "simulate_scenario").map(...)` after `modal deploy`.
  - Langfuse keys for remote code go in a Modal Secret: `modal secret create langfuse LANGFUSE_PUBLIC_KEY=... LANGFUSE_SECRET_KEY=... LANGFUSE_BASE_URL=...`.
- To win Modal's wish: make the GPU do real vectorised work (thousands of rollouts per scenario in one batch), make the parallel `.map()` visible in the UI/trace, and use a **Sandbox** for user-defined "what if?" scenarios (isolation is the reason, not decoration).

## Langfuse notes (Python SDK langfuse 5.3.x, OpenTelemetry-based)

- Account/keys: https://cloud.langfuse.com (EU) or https://us.cloud.langfuse.com (US). Project → Settings → API Keys.
- Env vars: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` (load **before** importing/initialising Langfuse).
- Docs index: https://langfuse.com/llms.txt (append `.md` to any docs URL for markdown).
  - SDK overview: https://langfuse.com/docs/observability/sdk/overview
  - Instrumentation: https://langfuse.com/docs/observability/sdk/instrumentation
  - Scores via SDK: https://langfuse.com/docs/evaluation/evaluation-methods/scores-via-sdk
  - Anthropic integration: https://langfuse.com/integrations/model-providers/anthropic
  - Observation types: https://langfuse.com/docs/observability/features/observation-types
  - Best practices (audit traces against this): https://langfuse.com/docs/observability/best-practices
- Current API (do not use v2 `langfuse.trace()` style):

```python
from langfuse import get_client, observe, propagate_attributes
langfuse = get_client()

with langfuse.start_as_current_observation(as_type="span", name="fan-question", input={"question": q}) as root:
    with propagate_attributes(user_id="demo-ana", session_id="replay-abc", metadata={"match_id": "metrica-1"}, tags=["ask"]):
        with langfuse.start_as_current_observation(as_type="retriever", name="match-state", input={"t": 1234}) as r:
            r.update(output=state)
        with langfuse.start_as_current_observation(as_type="generation", name="claude-answer", model="claude-sonnet-5-5") as g:
            g.update(output=text, usage_details={"input": 100, "output": 50})
        langfuse.score_current_trace(name="grounded", value=1, data_type="BOOLEAN")
    root.update(output={"answer": text})
trace_id = langfuse.get_current_trace_id()  # inside the context
langfuse.flush()  # in scripts / short-lived processes
```

- Observation types worth using: `span`, `generation`, `retriever` (match-state lookup), `tool` (Modal simulation), `agent`, `evaluator`.
- Scores: `create_score(name, value, trace_id=..., data_type="NUMERIC"|"BOOLEAN"|"CATEGORICAL")`, `score_current_trace(...)`, `span.score(...)`.
- Anthropic auto-instrumentation: `opentelemetry-instrumentation-anthropic` → `AnthropicInstrumentor().instrument()` (captures model, tokens, cost). This repo wraps the call manually so it works without the extra package; switch if you want automatic token capture.
- Trace URL for the demo: `langfuse.get_trace_url(trace_id=...)`.
- The Langfuse Claude plugin/MCP only helps the coding assistant read Langfuse data. **The app's SDK integration is what sends runtime traces.**
- Langfuse CLI for checking traces: `npx @langfuse/cli api traces list --limit 5` (with the env vars set).

## Other partners at the event (for reference)

AWS (Bedrock AgentCore matchday agent), Anthropic (Claude match analyst, $200 credits claim by Fri 18 Dec), Lovable, Temporal, Mistral. Details in the event repo README.
