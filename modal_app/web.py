"""Serve the whole View app on Modal as a public web endpoint.

    uv run python -m app.match            # once: builds data/processed/game1.npz
    uv run modal secret create view-secrets --from-dotenv .env
    uv run modal deploy modal_app/web.py

The image bundles the preprocessed tracking cache and the event CSV (not the raw 65 MB of
tracking). Keys come from the `view-secrets` Modal Secret, never from the image.
One container serves everyone, because replay sessions live in memory; it calls the GPU
simulator (`view-sim`) and creates Sandboxes (`view-sandbox`) like the local app does.
"""

from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[1]

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("fastapi[standard]", "pandas", "numpy", "langfuse>=5.3.0", "anthropic>=2.22.0", "python-dotenv")
    .add_local_file(ROOT / "data/processed/game1.npz", "/root/data/processed/game1.npz")
    .add_local_file(ROOT / "data/Sample_Game_1/Sample_Game_1_RawEventsData.csv",
                    "/root/data/Sample_Game_1/Sample_Game_1_RawEventsData.csv")
    .add_local_python_source("app", "modal_app")
    .add_local_dir(ROOT / "app/static", "/root/app/static")
)

app = modal.App("view-web", image=image)


@app.function(secrets=[modal.Secret.from_name("view-secrets")], max_containers=1, scaledown_window=1800, timeout=600)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def web():
    from app.main import app as fastapi_app
    from app.match import get_match

    get_match()   # load the match once per container
    return fastapi_app
