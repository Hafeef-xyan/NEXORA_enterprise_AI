"""Write the API's OpenAPI schema to a file for the frontend.

    python -m app.cli.export_openapi ../frontend/openapi.json

The frontend generates its TypeScript types from that file (npm run
api:types, or npm run api:sync to do both steps). The test
tests/test_openapi_snapshot.py fails when the committed file no longer
matches the API, so the frontend cannot drift from it silently.

Builds the app without its runtime (no models or MCP server). It does
need the settings (.env) and a reachable database, because importing
the app reflects the ERP tables (app/database/tables.py).
"""

import argparse
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any


def build_schema() -> dict[str, Any]:
    from app.main import create_app

    @asynccontextmanager
    async def no_runtime(app):
        yield

    return create_app(no_runtime).openapi()


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path, help="where to write openapi.json")
    args = parser.parse_args()

    args.output.write_text(render(build_schema()), encoding="utf-8", newline="\n")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
