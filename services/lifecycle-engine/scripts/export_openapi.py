"""Write docs/openapi.json: the HTTP contract of the engine's router (lifecycle_engine/api).

Run after changing a request/response schema:  python scripts/export_openapi.py
"""

import json
from pathlib import Path

from fastapi import FastAPI

from lifecycle_engine import ENGINE_VERSION
from lifecycle_engine.api.router import create_router
from lifecycle_engine.api.service import EngineService

ROOT = Path(__file__).resolve().parents[1]

app = FastAPI(title="FlagPilot Lifecycle Engine", version=ENGINE_VERSION)
app.include_router(create_router(EngineService()), prefix="/api/v1/engine", tags=["lifecycle-engine"])
out = ROOT / "docs" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=1) + "\n", encoding="utf-8")
print(f"wrote {out}")
