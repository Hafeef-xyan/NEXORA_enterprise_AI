"""The frontend's copy of the API schema matches the API.

frontend/openapi.json is what the frontend's TypeScript types are
generated from. If this fails, an endpoint or schema changed: run
`npm run api:sync` in frontend/ and commit both generated files.
"""

import json
from pathlib import Path

import pytest

from app.cli.export_openapi import build_schema


SNAPSHOT = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


@pytest.mark.skipif(not SNAPSHOT.exists(), reason="no frontend in this checkout")
def test_frontend_schema_snapshot_is_current():
    committed = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    current = build_schema()

    # Only the API surface: "info" carries APP_NAME and APP_VERSION,
    # which may differ between environments.
    for section in ("paths", "components"):
        assert committed.get(section) == current.get(section), (
            f"frontend/openapi.json is out of date ({section}). "
            "Run `npm run api:sync` in frontend/ and commit the result."
        )
