"""Write the API's OpenAPI schema to apps/web/openapi.json; the web app generates its
TypeScript types from it (`npm run api:types` in apps/web).

Run from apps/api after changing a route or a schema:  python scripts/export_openapi.py
"""

import json
import os
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
# The schema doesn't depend on configuration; placeholders let the app import without a .env.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("ENCRYPTION_KEY", "A" * 43 + "=")  # 32 zero bytes, strictly valid base64
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")

from app.main import app  # noqa: E402

out = API.parent / "web" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"wrote {out}")
