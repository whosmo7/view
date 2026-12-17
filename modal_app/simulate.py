"""Parallel match-scenario simulation on Modal.

One call of `simulate_scenario` = one scenario (e.g. current lineup vs a substitution).
Fan out with `simulate_scenario.map(scenarios)`. Each call runs a vectorised batch of
rollouts with torch on a GPU (falls back to CPU if no GPU is attached).

    uv run modal run modal_app/simulate.py      # test from your laptop
    uv run modal deploy modal_app/simulate.py   # make it callable from the backend

Milestone 2 in docs/PLAN.md replaces the toy model below with features from the replay.
"""

import modal

APP_NAME = "view-sim"
app = modal.App(APP_NAME)

image = modal.Image.debian_slim(python_version="3.12").pip_install("numpy", "torch")

N_ROLLOUTS = 20_000


@app.function(image=image, gpu="T4", timeout=120)
def simulate_scenario(scenario: dict) -> dict:
    """Roll out `N_ROLLOUTS` short futures for one scenario and aggregate them.

    scenario: {"name": str, "horizon_min": int, "fatigue_index": float (0..1),
               "width_m": float, "change": str | None}
    """
    import time
    import zlib

    import torch

    t0 = time.time()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    g = torch.Generator(device=device).manual_seed(zlib.crc32(scenario.get("name", "").encode()))

    horizon = int(scenario.get("horizon_min", 10))
    fatigue = float(scenario.get("fatigue_index", 0.5))
    width = float(scenario.get("width_m", 45.0))
    fresh_legs = 0.35 if scenario.get("change") else 0.0

    # Toy, transparent model: chance per minute the tired flank concedes a dangerous entry.
    base = 0.02 + 0.05 * max(0.0, fatigue - fresh_legs) + 0.0008 * max(0.0, width - 40.0)
    events = torch.rand((N_ROLLOUTS, horizon), generator=g, device=device) < base
    conceded = events.any(dim=1).float()
    first = torch.where(events.any(dim=1), events.float().argmax(dim=1).float(), torch.full((N_ROLLOUTS,), float("nan"), device=device))

    return {
        "scenario": scenario.get("name"),
        "change": scenario.get("change"),
        "rollouts": N_ROLLOUTS,
        "p_dangerous_entry": round(conceded.mean().item(), 3),
        "median_minute_of_first_entry": None if conceded.sum() == 0 else round(first.nanmedian().item(), 1),
        "device": device,
        "elapsed_s": round(time.time() - t0, 3),
    }


@app.local_entrypoint()
def main():
    scenarios = [
        {"name": "current-lineup", "horizon_min": 10, "fatigue_index": 0.8, "width_m": 52, "change": None},
        {"name": "sub-left-back", "horizon_min": 10, "fatigue_index": 0.8, "width_m": 52, "change": "Home LB off, fresh LB on"},
        {"name": "narrow-shape", "horizon_min": 10, "fatigue_index": 0.8, "width_m": 42, "change": None},
    ]
    for result in simulate_scenario.map(scenarios):
        print(result)
