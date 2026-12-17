"""Fan-written "what if?" scenarios, run in an isolated Modal Sandbox.

Why a Sandbox: the fan's code is untrusted. Each run gets a fresh container with
no network (block_network=True), no secrets, 1 CPU, 1 GiB and a hard timeout, so custom
code can't touch the shared app, other fans' data, or our API keys.

The fan writes:

    def what_if(rates, players, minute):
        rates["opp_entry_left"] *= 0.5
        return rates

`rates` are the per-minute rates the GPU simulator uses (built from revealed match data),
`players` are our players' workload/side/depth, `minute` is the replay minute.
"""

from __future__ import annotations

import json
import time

import modal

APP_NAME = "view-sandbox"
TIMEOUT_S = 60
image = modal.Image.debian_slim(python_version="3.12").pip_install("numpy")

RUNNER = r'''
import json, sys, math
import numpy as np

payload = json.loads(sys.argv[1])
base = payload["scenario"]
ns = {}
try:
    exec(compile(payload["code"], "what_if.py", "exec"), ns)
    fn = ns["what_if"]
    custom = fn(dict(base["rates"]), [dict(p) for p in payload["players"]], payload["minute"])
except Exception as e:
    print(json.dumps({"ok": False, "stage": "user_code", "error": f"{type(e).__name__}: {e}"}))
    sys.exit(0)

KEYS = ["team_shot", "opp_shot", "opp_entry_left", "opp_entry_centre", "opp_entry_right"]
if not isinstance(custom, dict):
    print(json.dumps({"ok": False, "stage": "validate", "error": "what_if must return the rates dict"}))
    sys.exit(0)
clean = {}
for k in KEYS:
    v = custom.get(k, base["rates"][k])
    if not isinstance(v, (int, float)) or math.isnan(v):
        print(json.dumps({"ok": False, "stage": "validate", "error": f"rate {k} must be a number"}))
        sys.exit(0)
    clean[k] = float(min(max(v, 0.0), 5.0))   # clamp to a sane per-minute range

def rollouts(rates, n=50_000, horizon=base["horizon_min"], spm=6, seed=11):
    rng = np.random.default_rng(seed)
    dt = 1 / spm
    ev = base["evidence"]
    r = np.stack([rng.gamma(max(ev.get(k, 1), 1), rates[k] / max(ev.get(k, 1), 1), n) for k in KEYS], 1)
    p = 1 - np.exp(-r * dt)
    hits = rng.random((n, horizon * spm, len(KEYS))) < p[:, None, :]
    conv = base.get("conversion", 0.11)
    tg = (rng.random(hits[:, :, 0].shape) < conv) & hits[:, :, 0]
    og = (rng.random(hits[:, :, 1].shape) < conv) & hits[:, :, 1]
    e = hits[:, :, 2:].sum(1)
    return {
        "p_team_shot": round(float(hits[:, :, 0].any(1).mean()), 3),
        "p_opp_shot": round(float(hits[:, :, 1].any(1).mean()), 3),
        "p_team_goal": round(float(tg.any(1).mean()), 3),
        "p_opp_goal": round(float(og.any(1).mean()), 3),
        "opp_entries_expected": {s: round(float(e[:, i].mean()), 2) for i, s in enumerate(["left", "centre", "right"])},
    }

print(json.dumps({"ok": True, "rates_custom": clean, "baseline": rollouts(base["rates"]), "custom": rollouts(clean), "rollouts": 50_000}))
'''


def run_what_if(code: str, scenario: dict, players: list[dict], minute: int) -> dict:
    """Create a throwaway Sandbox, run the fan's code + rollouts in it, return parsed results."""
    t0 = time.time()
    config = {"block_network": True, "secrets": "none", "cpu": 1, "memory_mb": 1024, "timeout_s": TIMEOUT_S}
    payload = json.dumps({"code": code, "scenario": scenario, "players": players, "minute": minute})
    sb = None
    try:
        app = modal.App.lookup(APP_NAME, create_if_missing=True)
        sb = modal.Sandbox.create(
            "python", "-c", RUNNER, payload,
            app=app, image=image, block_network=True, cpu=1, memory=1024, timeout=TIMEOUT_S,
        )
        sb.wait()
        stdout, stderr = sb.stdout.read(), sb.stderr.read()
        result = json.loads(stdout.strip().splitlines()[-1]) if stdout.strip() else {"ok": False, "stage": "runtime", "error": stderr[-500:] or "no output"}
        return {**result, "sandbox_id": sb.object_id, "returncode": sb.returncode, "stderr": stderr[-500:],
                "elapsed_s": round(time.time() - t0, 2), "sandbox_config": config}
    except Exception as e:
        return {"ok": False, "stage": "sandbox", "error": f"{type(e).__name__}: {e}",
                "sandbox_id": getattr(sb, "object_id", None), "elapsed_s": round(time.time() - t0, 2), "sandbox_config": config}
    finally:
        if sb is not None:
            try:
                sb.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    demo = {"horizon_min": 10, "conversion": 0.11,
            "rates": {"team_shot": 0.15, "opp_shot": 0.09, "opp_entry_left": 0.22, "opp_entry_centre": 0.22, "opp_entry_right": 0.39},
            "evidence": {"team_shot": 7, "opp_shot": 3, "opp_entry_left": 3, "opp_entry_centre": 3, "opp_entry_right": 5}}
    code = 'def what_if(rates, players, minute):\n    rates["opp_entry_right"] *= 0.5\n    import socket\n    return rates\n'
    print(json.dumps(run_what_if(code, demo, [], 25), indent=1))
