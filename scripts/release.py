"""Release checks: one version for the whole repository.

    python scripts/release.py check            # CI on every pull request
    python scripts/release.py check --tag v1.2.0
    python scripts/release.py notes 1.2.0      # the CHANGELOG section

VERSION at the root is the version; the frontend's package.json and
package-lock.json must match it, CHANGELOG.md must have a section for it,
and docs/releases/ must have a page and a record for it. With --tag (the release
workflow), the tag must be "v" + VERSION.
Standard library only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MADE_OF = "## What it is made of"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
SECTION = re.compile(r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?\s*$")


def version() -> str:
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def changelog_sections(text: str) -> dict[str, str]:
    """Version -> its section's body, from Keep a Changelog headings."""

    sections: dict[str, str] = {}
    current: str | None = None
    lines: list[str] = []
    for line in text.splitlines():
        match = SECTION.match(line)
        if match:
            if current is not None:
                sections[current] = "\n".join(lines).strip()
            current, lines = match["version"], []
        elif line.startswith("[") and "]: " in line:
            continue  # link references at the end
        elif current is not None:
            lines.append(line)
    if current is not None:
        sections[current] = "\n".join(lines).strip()
    return sections


def problems(tag: str | None) -> list[str]:
    found: list[str] = []
    ver = version()
    if not SEMVER.match(ver):
        found.append(f"VERSION is {ver!r}: not MAJOR.MINOR.PATCH.")

    package = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))
    for name, value in (
        ("frontend/package.json", package.get("version")),
        ("frontend/package-lock.json", lock.get("version")),
        ("frontend/package-lock.json (packages[''])", lock["packages"][""].get("version")),
    ):
        if value != ver:
            found.append(f"{name} has version {value!r}, VERSION has {ver!r}.")

    sections = changelog_sections((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    if "Unreleased" not in sections:
        found.append("CHANGELOG.md has no '## [Unreleased]' section.")
    if not sections.get(ver):
        found.append(f"CHANGELOG.md has no '## [{ver}] - YYYY-MM-DD' section, or it is empty.")

    page = f"docs/releases/{ver}.md"
    if not (ROOT / page).is_file():
        found.append(f"{page} is missing: why this version exists and what it can do.")
    elif f"({ver}.md)" not in (ROOT / "docs/releases/README.md").read_text(encoding="utf-8"):
        found.append(f"docs/releases/README.md doesn't list {ver}.")
    elif MADE_OF not in (ROOT / page).read_text(encoding="utf-8"):
        found.append(f"{page} has no '{MADE_OF}' section.")

    # What it was made of, written by scripts/release_record.py.
    record_path = ROOT / f"docs/releases/{ver}.json"
    if not record_path.is_file():
        found.append(f"docs/releases/{ver}.json is missing: run scripts/release_record.py write.")
    else:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("version") != ver:
            found.append(f"docs/releases/{ver}.json is for version {record.get('version')!r}.")
        if not record.get("evals", {}).get("passed"):
            found.append(f"docs/releases/{ver}.json has no passed evals (write --evals).")

    if tag is not None and tag != f"v{ver}":
        found.append(f"The tag is {tag!r}, but VERSION says v{ver}.")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="versions agree and the changelog has them")
    check.add_argument("--tag", help="the git tag being released, e.g. v1.2.0")
    notes = commands.add_parser("notes", help="print a version's CHANGELOG section")
    notes.add_argument("version")
    args = parser.parse_args()

    if args.command == "notes":
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        body = changelog_sections(text).get(args.version)
        if not body:
            print(f"No CHANGELOG section for {args.version}.", file=sys.stderr)
            return 1
        print(body)
        return 0

    found = problems(args.tag)
    for problem in found:
        print(f"::error::{problem}")
    if not found:
        print(f"Version {version()}: VERSION, frontend, CHANGELOG and its record agree.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
