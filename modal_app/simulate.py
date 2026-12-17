"""Parallel "what next?" match simulation on Modal GPUs.

One call of `simulate_scenario` = one scenario (current shape, a substitution, a tactical tweak).
The backend fans scenarios out with `simulate_scenario.map(scenarios)`, so every scenario runs
in its own GPU container at the same time. Inside each call, torch runs N_ROLLOUTS futures
as one vectorised batch on the GPU.

Inputs are transparent per-minute rates built from revealed match data (see app/scenarios.py).
Each rollout first samples its own rates from a Gamma distribution (more evidence = tighter),
then simulates the next `horizon_min` minutes in 10-second steps.

    uv run modal run modal_app/simulate.py      # quick test with made-up rates
    uv run modal deploy modal_app/simulate.py   # make it callable from the backend
"""

import modal

APP_NAME = "view-sim"
app = modal.App(APP_NAME)

image = modal.Image.debian_slim(python_version="3.12").pip_install("torch==2.*", "numpy")

N_ROLLOUTS = 100_000
STEPS_PER_MIN = 6


@app.function(image=image, gpu="T4", timeout=180, scaledown_window=900)
def simulate_scenario(scenario: dict) -> dict:
    """scenario = {
        "name": str, "label": str, "horizon_min": int, "team": "Home"|"Away", "seed": int,
        "rates": {"team_shot", "opp_shot", "opp_entry_left", "opp_entry_centre", "opp_entry_right"} per minute,
        "evidence": {same keys: number of observed events behind each rate},
        "conversion": float  (goal probability per shot)
    }"""
    import time

    import torch

    t0 = time.time()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    g = torch.Generator(device=device).manual_seed(int(scenario.get("seed", 7)))
    n, steps = N_ROLLOUTS, int(scenario["horizon_min"]) * STEPS_PER_MIN
    dt = 1.0 / STEPS_PER_MIN

    def sample_rate(key: str) -> torch.Tensor:
        # Gamma(k, rate/k): mean = rate, spread shrinks as evidence k grows.
        rate = max(float(scenario["rates"][key]), 1e-4)
        k = max(float(scenario["evidence"].get(key, 1)), 1.0)
        conc = torch.full((n,), k, device=device)
        return torch._standard_gamma(conc, generator=g) * (rate / k)

    keys = ["team_shot", "opp_shot", "opp_entry_left", "opp_entry_centre", "opp_entry_right"]
    rates = torch.stack([sample_rate(k) for k in keys], dim=1)                  # (n, 5)
    p_step = 1 - torch.exp(-rates * dt)                                        # (n, 5)
    u = torch.rand((n, steps, len(keys)), generator=g, device=device)
    hits = u < p_step[:, None, :]                                              # (n, steps, 5)

    team_shots = hits[:, :, 0]
    opp_shots = hits[:, :, 1]
    conv = float(scenario.get("conversion", 0.11))
    team_goals = (torch.rand(team_shots.shape, generator=g, device=device) < conv) & team_shots
    opp_goals = (torch.rand(opp_shots.shape, generator=g, device=device) < conv) & opp_shots

    # Who shoots first? (index of first shot, steps if none)
    big = torch.full((n,), steps, device=device)
    first_team = torch.where(team_shots.any(1), team_shots.float().argmax(1), big)
    first_opp = torch.where(opp_shots.any(1), opp_shots.float().argmax(1), big)
    entries = hits[:, :, 2:].sum(1).float()                                    # (n, 3)

    def pct(x):
        return round(float(x.float().mean().item()), 3)

    def band(x):
        q = torch.quantile(x.float()[:20000], torch.tensor([0.1, 0.9], device=device))
        return [round(float(q[0]), 1), round(float(q[1]), 1)]

    return {
        "name": scenario["name"],
        "label": scenario.get("label", scenario["name"]),
        "team": scenario.get("team"),
        "horizon_min": scenario["horizon_min"],
        "rollouts": n,
        "p_team_shot": pct(team_shots.any(1)),
        "p_opp_shot": pct(opp_shots.any(1)),
        "p_team_goal": pct(team_goals.any(1)),
        "p_opp_goal": pct(opp_goals.any(1)),
        "next_shot": {
            "team": pct(first_team < first_opp),
            "opp": pct(first_opp < first_team),
            "none": pct((first_team == steps) & (first_opp == steps)),
        },
        "opp_entries_expected": {
            "left": round(float(entries[:, 0].mean()), 2),
            "centre": round(float(entries[:, 1].mean()), 2),
            "right": round(float(entries[:, 2].mean()), 2),
        },
        "opp_entries_left_80pct_band": band(entries[:, 0]),
        "device": torch.cuda.get_device_name(0) if device == "cuda" else "cpu",
        "elapsed_s": round(time.time() - t0, 3),
    }


@app.local_entrypoint()
def main():
    base = {"horizon_min": 10, "team": "Home", "conversion": 0.11,
            "evidence": {"team_shot": 6, "opp_shot": 2, "opp_entry_left": 5, "opp_entry_centre": 5, "opp_entry_right": 4}}
    scenarios = [
        {**base, "name": "current", "seed": 1, "rates": {"team_shot": 0.2, "opp_shot": 0.07, "opp_entry_left": 0.6, "opp_entry_centre": 0.5, "opp_entry_right": 0.4}},
        {**base, "name": "sub-tired-left", "seed": 2, "rates": {"team_shot": 0.2, "opp_shot": 0.06, "opp_entry_left": 0.4, "opp_entry_centre": 0.5, "opp_entry_right": 0.4}},
    ]
    for r in simulate_scenario.map(scenarios):
        print(r)
