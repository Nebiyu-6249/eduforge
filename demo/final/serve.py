"""Start the backend for the recording, with `env.local` loaded.

A fresh database under `work/`, the real model from `backend/.env`, the mock
Blackboard, and the demo access code. Nothing here touches the live site.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BACKEND = ROOT / "backend"
ENV = HERE / "env.local"

if not ENV.exists():
    raise SystemExit(f"{ENV} is missing. See demo/final/README.md.")

for line in ENV.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    os.environ[key.strip()] = value.strip()

if os.environ.get("LLM_PROVIDER", "fake") in ("fake", "none", ""):
    raise SystemExit("LLM_PROVIDER is not a real model. Never record with the fake one.")

(HERE / "work").mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

import app.models  # noqa: E402,F401
from app.db import Base, engine  # noqa: E402

Base.metadata.create_all(engine)

import uvicorn  # noqa: E402

from app.main import app  # noqa: E402

print(f"model: {os.environ['LLM_PROVIDER']} {os.environ.get('LLM_MODEL', '')}", flush=True)
uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
