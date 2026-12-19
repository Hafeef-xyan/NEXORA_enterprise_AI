"""Check the Grafana dashboards in monitoring/grafana/dashboards.

Grafana loads a broken dashboard file silently (it logs and skips it),
so CI checks what it would trip on: valid JSON, unique UIDs, panels
that fit the 24-column grid without overlapping, and data sources that
are provisioned (monitoring/grafana/provisioning/datasources).

    python monitoring/check_dashboards.py
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
DASHBOARDS = HERE / "grafana" / "dashboards"
DATASOURCES = HERE / "grafana" / "provisioning" / "datasources" / "datasources.yml"
GRID_WIDTH = 24
# Grafana's own data sources, always present.
BUILT_IN = {"-- Grafana --", "grafana"}


def provisioned_uids() -> set[str]:
    text = DATASOURCES.read_text(encoding="utf-8")
    return set(re.findall(r"^\s+uid:\s*(\S+)\s*$", text, flags=re.MULTILINE))


def datasource_uids(node: object) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        source = node.get("datasource")
        if isinstance(source, dict) and source.get("uid"):
            found.add(str(source["uid"]))
        for value in node.values():
            found |= datasource_uids(value)
    elif isinstance(node, list):
        for value in node:
            found |= datasource_uids(value)
    return found


def check(path: Path, known: set[str], seen_uids: dict[str, Path]) -> list[str]:
    problems: list[str] = []
    try:
        board = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"not valid JSON: {exc}"]

    uid = board.get("uid")
    if not uid:
        problems.append("has no uid (links and the home dashboard need a stable one)")
    elif uid in seen_uids:
        problems.append(f"uid {uid!r} is also used by {seen_uids[uid].name}")
    else:
        seen_uids[uid] = path

    if not board.get("title"):
        problems.append("has no title")

    occupied: dict[tuple[int, int], str] = {}
    panel_ids: set[int] = set()
    for panel in board.get("panels", []):
        title = panel.get("title", "?")
        if panel.get("id") in panel_ids:
            problems.append(f"panel id {panel.get('id')} is used twice")
        panel_ids.add(panel.get("id"))

        pos = panel.get("gridPos") or {}
        x, y, w, h = (pos.get(key) for key in ("x", "y", "w", "h"))
        if not all(isinstance(value, int) for value in (x, y, w, h)):
            problems.append(f"panel {title!r} has no complete gridPos")
            continue
        if x < 0 or w <= 0 or x + w > GRID_WIDTH:
            problems.append(f"panel {title!r} does not fit the {GRID_WIDTH}-column grid")
        for column in range(x, x + w):
            for line in range(y, y + h):
                if (column, line) in occupied:
                    problems.append(f"panel {title!r} overlaps {occupied[column, line]!r}")
                    break
                occupied[column, line] = title
            else:
                continue
            break

        if panel.get("type") != "row" and not panel.get("targets"):
            problems.append(f"panel {title!r} has no queries")

    for missing in sorted(datasource_uids(board) - known - BUILT_IN):
        if not missing.startswith("$"):
            problems.append(f"uses data source {missing!r}, which is not provisioned")

    return problems


def main() -> int:
    known = provisioned_uids()
    seen: dict[str, Path] = {}
    files = sorted(DASHBOARDS.glob("*.json"))
    if not files:
        print(f"No dashboards in {DASHBOARDS}")
        return 1

    failed = False
    for path in files:
        problems = check(path, known, seen)
        if problems:
            failed = True
            for problem in problems:
                print(f"{path.name}: {problem}")
        else:
            print(f"{path.name}: OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
