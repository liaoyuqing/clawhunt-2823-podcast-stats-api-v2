"""Write the generated OpenAPI document to docs/openapi.json.

Usage: python scripts/export_openapi.py
The database is not touched: FastAPI builds the schema from the app object.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import app  # noqa: E402


def main() -> int:
    document = app.openapi()
    target = PROJECT_ROOT / "docs" / "openapi.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    paths = sorted(document["paths"])
    print(f"openapi: {target.relative_to(PROJECT_ROOT).as_posix()}")
    print(f"paths: {len(paths)}")
    for path in paths:
        methods = ", ".join(sorted(document["paths"][path]))
        print(f"  {methods.upper():6s} {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
