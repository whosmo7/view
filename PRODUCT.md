# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Football fans following a match on their phone (second screen, one hand, glancing between the game and the app). The hackathon demo runs the same app on a laptop in front of judges for two minutes.

## Product Purpose
View (Matchday Voice League) is a match companion: the fan follows a replayed match as if live, asks what is happening and gets a short answer grounded in the match data, makes predictions against friends, and hears spoken commentary of key moments. Success: a fan understands the game better in one glance and plays along.

## Positioning
Answers come only from the match data revealed so far (tracking + events), never from the future, and forecasts come from real parallel simulations rather than opinion.

## Operating Context
Built at Cottage Clásico ’26 Hack Night (17 Dec 2026) for Modal's Moment Machine challenge and the Langfuse best-traced-agent prize. Live at https://whosmo7--view-web-web.us-east.modal.run. Data: Metrica Sports Sample_Game_1 (anonymised: "Home 7", "Away 21"), Home won 3-0.

## Capabilities and Constraints
- Three fan-facing areas: Ask (voice + text), Predict (three data-resolvable cards, mini-league), Commentary (spoken feed of key moments).
- Forecasts run on Modal GPUs; custom tactics run in an isolated Modal Sandbox. Fans don't care about the machinery: show outcomes in fan language, keep the tech as a quiet footnote.
- No pitch/player-dot map in the fan UI.
- Every interaction is traced in Langfuse; a trace link stays reachable for the demo but is not fan-facing chrome.
- Replay clock is server-owned; no rewinding.

## Brand Commitments
Name: View. Fatigue is always called a workload estimate, never an injury or medical claim.

## Evidence on Hand
Real match data (Metrica sample), real simulation output, three seeded demo friends (Ana, Kofi, Priya, Sam) labelled as demo. No real users, testimonials or partnerships: none may be invented.

## Product Principles
- Glanceable first: one answer, one number, one action.
- Never spoil the future; never overclaim certainty.
- The fan sees football, not infrastructure.
