MATCHDAY VOICE LEAGUE
Implementation brief for Claude

PROJECT GOAL
Build a small, demo-ready football match companion for the Modal Moment Machine hackathon challenge. Fans follow a replay as if it were live, ask a voice or text assistant for individual updates, make predictions, and compete with friends in a mini-league. Modal runs parallel match simulations. Langfuse traces the assistant and prediction workflow.

The first priority is one complete, reliable loop, not a large feature set:
match replay -> fan question -> data-grounded answer -> Modal simulation -> prediction -> score/leaderboard -> Langfuse trace.

HACKATHON CONTEXT
- Solo build with about three hours of hacking time.
- Modal challenge: build live models that explain fatigue, injury risk, and tactics as the match unfolds, as a simulator or live feed. Modal's wish is strong use of serverless GPUs and Sandboxes.
- There is also a prize for best traced agent with Langfuse.
- Demo judging asks whether it works, feels matchday-relevant, uses the technology well, and is creative.
- Submit one repository or live URL.
- The event repository and source list: https://github.com/malgamves/cottage-classico

PRODUCT CONCEPT
Working name: Matchday Voice League.

A fan joins a small fantasy-football-style mini-league and follows a match replay. They can ask questions such as:
- “Who looks tired?”
- “Why is our left side exposed?”
- “Should the manager make a change?”

The assistant answers briefly using only the match state available at that replay time. It can speak the answer. Fans can also enter predictions. Support three prediction categories in the data model and interface:
1. Substitution: predict which player or position will be changed and/or a time window.
2. Tactical change: predict a defined tactical response or which team will control a specified area.
3. Match event: predict a resolvable event or outcome over a defined time window.

Use the same prediction-card structure for each category: type, question, choices, deadline, resolution source/rule, and points. Only offer predictions that the selected data can actually resolve. If a source does not record a type of event, hide that card or mark it as a demo-only prediction; never silently invent ground truth.

DATA PLAN
Primary source: Metrica Sports sample data.
https://github.com/metrica-sports/sample-data

It includes anonymised sample matches with tracking and events on the same match timeline. Use one match for the first demo. Team/player identities are anonymous, so label them “Home 7”, “Away 11”, etc. Inspect the actual files and event types before building prediction scoring.

Data handling:
- Treat the match as a replayed/simulated live feed, not a real live tracking service.
- Preprocess the chosen match into a usable timeline. At each replay time, expose only frames/events up to that time. Keep future events hidden from the assistant and prediction UI until the replay reaches them.
- Convert normalized coordinates to pitch coordinates using the supplied match/pitch metadata where available.
- Calculate only transparent indicators that can be supported by the data: recent running/sprint workload, changes in speed/activity as a fatigue proxy, team width/spacing/line position, and recent events.
- Describe fatigue as an estimate/proxy. Do not make medical claims or claim to diagnose injury risk.
- Do not commit raw datasets to a public repository unless their terms clearly allow redistribution. Prefer a documented download/import step and cite/acknowledge the data source.

Optional second source if there is time: SkillCorner Open Data, listed in the hackathon README as ten A-League tracking matches plus season physical aggregates, with an MIT license. Do not combine it with Metrica events unless there is a reliable match-level join. It is not required for the MVP.
https://github.com/SkillCorner/opendata

StatsBomb Open Data is an optional source for events/lineups, but it is not continuous full-match tracking. Do not assume its matches correspond to a selected tracking match. Observe its user agreement and attribution terms if used.
https://github.com/hudl/open-data

SYSTEM SHAPE
1. Frontend
   - Match clock, score, simple pitch view, and current insight.
   - Ask-by-voice control with text input fallback.
   - Prediction cards with choices and deadline.
   - Mini-league leaderboard and recent results.
   - Voice input/output is a presentation layer over the same text question/answer API. If voice recognition is unreliable or slow to integrate, keep text interaction usable and add speech output as a progressive enhancement.

2. Backend/API
   - Owns match replay state and only serves data visible at the current simulated time.
   - Computes or retrieves the current match summary.
   - Calls the language model with structured evidence and a narrow task: answer the fan question, explain the evidence, and avoid unsupported claims.
   - Calls Modal for parallel scenario simulation when the request needs a forecast or “what if?” analysis.
   - Saves submitted predictions before their resolution time and scores them only when the replay reaches the deadline.
   - Returns a structured answer, evidence snippets/metrics, simulation summary, and trace identifier to the frontend.

3. Modal
   - Implement a remote Modal Function for one simulation scenario and fan out independent scenario inputs with Modal Function.map().
   - Start with deterministic, explainable scenario rollouts based on observed match-state features. For example, compare the current lineup with a hypothetical substitution, or test likely pressure/space changes over a short horizon.
   - Return aggregated possible outcomes, probabilities/ranges, and a short explanation-friendly summary.
   - Use a GPU only if the simulation implementation benefits from it. Prefer a small vectorized batch of rollouts on a GPU over adding a GPU without meaningful work. Make the GPU use visible in code/config and in the demo.
   - Modal Sandbox is a stretch goal for an isolated user-created “what if?” scenario. A Sandbox is not needed for fixed trusted simulation code. If implementing it, keep its purpose explicit: isolate a custom scenario/analysis from the shared app and other users.
   - Keep Modal secrets and API credentials out of source control and browser code.

4. Langfuse
   - Use Langfuse for the running Matchday Voice League agent from the first working assistant interaction through the final demo. It does not need to trace every shell command or coding step.
   - Create a Langfuse Cloud project and use the current supported Python SDK. Consult the latest SDK docs rather than copying legacy APIs.
   - Create one trace per fan interaction. Attach match_id/replay session and demo user_id as attributes.
   - Trace these steps as nested observations where practical: user question, match-state retrieval, feature summary, Modal simulation request/results, Claude generation, final answer, prediction submission, and prediction resolution/score.
   - Record enough input/output to show what evidence supported an answer. Avoid logging secrets. Keep Langfuse secret/public keys on the server side, preferably in a Modal Secret for remote functions.
   - Add useful scores: answer grounded in available metrics, simulation completed, prediction resolved correctly, and user feedback if available.
   - Expose the Langfuse trace/session in the demo, then open Langfuse and show the complete question-to-answer/simulation path.
   - The Langfuse Claude plugin/MCP is optional and is for Claude (the coding assistant) to inspect/manage Langfuse. It does not instrument the app. The app's SDK integration is what sends runtime traces.

5. Persistence
   - Use the lightest persistence already available in the repository. For a short demo, seeded demo users and a small local database or simple hosted store are sufficient.
   - Persist prediction entries and points across refresh if practical. Do not spend MVP time on account registration, payments, complex friend invitations, or production-scale database design.

IMPLEMENTATION ORDER
Keep working code at every step. First inspect the current repository and preserve useful existing structure. If there is no project yet, scaffold the smallest stack that supports a playable web interface and backend. Do not overwrite unrelated user work. Create a GitHub repository for this project and keep it separate from unrelated projects.

Milestone 1 - Replay works
- Load one Metrica match.
- Show a clock that advances through it.
- Display current score/events if available.
- Enforce the replay boundary so future events are not visible early.

Milestone 2 - Match state and one Modal simulation
- Calculate a small feature summary for the current replay window.
- Call a remote Modal simulation function.
- Run multiple scenario inputs in parallel and display the aggregate result.
- Include a fallback message if Modal is unavailable, while making the successful Modal path the demo path.

Milestone 3 - Assistant and Langfuse
- Add one text question path and a concise answer grounded in current features/results.
- Add speech input/output if time allows.
- Add a complete Langfuse trace for the interaction, including match time, evidence, Modal result, and final answer.

Milestone 4 - Prediction game
- Implement at least one reliable prediction card and scoring rule.
- Add the remaining categories only when their resolution is supported by the selected match data.
- Display points and a seeded mini-league leaderboard.
- Trace prediction creation/resolution and add a Langfuse score.

Milestone 5 - Demo polish
- Make the first interaction easy to trigger.
- Show the match replay, assistant answer, Modal simulation, locked prediction, resolved score, leaderboard, and corresponding Langfuse trace.
- Keep the UI readable on one screen; avoid spending the build window on visual polish before the loop works.

MVP ACCEPTANCE CHECKLIST
- A user can start/pause or advance a replay and see the simulated match clock.
- The assistant answers a question using only current/revealed match information.
- The answer includes concrete evidence from the match summary.
- A user can submit a prediction before its deadline.
- A Modal remote call runs multiple scenarios in parallel and returns a visible result.
- At least one prediction resolves from actual replay data and updates points.
- A Langfuse trace shows the user question, evidence, Modal call/result, assistant answer, and score/resolution.
- The UI has a usable text fallback if voice input is unavailable.
- No API keys or secrets are committed to GitHub or exposed to the browser.

TWO-MINUTE DEMO SCRIPT
1. Start the replay and show the match clock advancing.
2. Ask: “Why is the left side exposed?”
3. Show the assistant's short answer and the workload/shape evidence behind it.
4. Run Modal’s parallel futures for current lineup versus a hypothetical change.
5. Lock in a prediction card before advancing the replay.
6. Advance to its resolution, show points and the mini-league leaderboard.
7. Open Langfuse and show the trace from question through match state, Modal results, answer, and score.

BUILD PRINCIPLES
- Build one end-to-end demo path before adding breadth.
- Treat all predictions as estimates; show uncertainty and explain the evidence.
- Keep prediction outcomes data-grounded and avoid leaking future replay events.
- Keep the voice interface simple and provide text as a fallback.
- Use Modal for real simulation work, not as a decorative integration.
- Use Langfuse on the live app workflow, not just as a separate dashboard/plugin.
- Do not add ClickHouse unless the core loop is already reliable and time remains.

USEFUL DOCS
Modal parallel functions: https://modal.com/docs/guide/scale
Modal GPU functions: https://modal.com/docs/guide/gpu
Modal Sandboxes: https://modal.com/docs/guide/sandboxes
Modal environments: https://modal.com/docs/guide/environments
Langfuse Python SDK: https://langfuse.com/docs/observability/sdk/overview
Langfuse scores: https://langfuse.com/docs/evaluation/evaluation-methods/scores-via-sdk
Langfuse Anthropic integration: https://langfuse.com/integrations/model-providers/anthropic
Langfuse Claude plugin: https://claude.com/plugins/langfuse
