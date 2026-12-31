"""What a release was made of, read from that release's own code.

    python scripts/release_record.py write  [--root DIR] [--commit SHA] [--evals summary.json]
    python scripts/release_record.py check  [--root DIR]

Run it with the backend's Python (it imports the app). `write` saves
docs/releases/<version>.json: the prompts (as hashes), the models and
settings of each setup, the search settings, the main packages and
images, and the eval results. `check` builds it again and fails when the
saved one differs, so a record can't quietly go stale. The release gate
(llm-evals.yml) runs `check`.

Only defaults from the code are recorded, never this machine's .env.

For an older release, give --root its unpacked code:

    git archive v1.1.0 | tar -x -C /tmp/nexora-1.1.0
    python scripts/release_record.py check --root /tmp/nexora-1.1.0
"""

import argparse
import inspect
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
RECORDS = REPO / "docs" / "releases"

ROLES = ("supervisor", "sales", "finance", "operations", "inventory", "hr", "rag")
PACKAGES = (
    "fastapi",
    "langgraph",
    "langchain-core",
    "langchain-ollama",
    "langchain-groq",
    "langchain-google-genai",
    "langchain-postgres",
    "sentence-transformers",
    "faster-whisper",
    "langfuse",
    "sqlalchemy",
    "mcp",
)
# Written once, by hand or by `write`: not derived from the code.
NOT_FROM_CODE = ("commit", "evals")


def load_app(root: Path) -> None:
    """Make `import app` mean the app of `root`."""

    # Needed to import it; nothing connects.
    os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://nobody@localhost/nothing")
    sys.path.insert(0, str(root / "backend"))

    import app.core.config as config

    if not Path(config.__file__).resolve().is_relative_to(root.resolve()):
        raise SystemExit(f"Imported {config.__file__}, not the code in {root}.")


def code_defaults() -> dict[str, Any]:
    """Every setting as the code has it, whatever .env or the shell says."""

    from app.core.config import Settings

    return {
        name: field.get_default(call_default_factory=False)
        for name, field in Settings.model_fields.items()
    }


def production_providers(root: Path) -> dict[str, str]:
    """The *_PROVIDER defaults of compose.prod.yaml."""

    text = (root / "compose.prod.yaml").read_text(encoding="utf-8")
    return dict(re.findall(r"^\s+(\w+_PROVIDER): \$\{\w+:-(\w+)\}", text, re.MULTILINE))


def setup(defaults: dict[str, Any], providers: dict[str, str]) -> dict[str, Any]:
    """The models one setup uses: the main one and its backup, by role."""

    def provider(name: str, local: str) -> str:
        return providers.get(name, defaults.get(name, local))

    chat = provider("LLM_PROVIDER", "ollama")
    models = {}
    for role in ROLES:
        if chat == "groq":
            prefix = {"supervisor": "GROQ_SUPERVISOR", "rag": "GROQ_RAG"}.get(role, "GROQ_AGENT")
            pair = (defaults[f"{prefix}_MODEL"], defaults[f"{prefix}_FALLBACK_MODEL"])
        elif role == "rag":
            pair = (defaults["RAG_GENERATION_LLM"], defaults["RAG_FALLBACK_MODEL"])
        else:
            prefix = role.upper()
            pair = (defaults[f"{prefix}_PRIMARY_MODEL"], defaults[f"{prefix}_FALLBACK_MODEL"])
        models[role] = {"main": pair[0], "backup": pair[1]}

    from app.rag import embeddings

    local_embedding = getattr(embeddings, "LOCAL_MODEL", embeddings.MODEL_NAME)
    speech = provider("SPEECH_PROVIDER", "none")
    contexts = {}
    if chat == "ollama":
        # The app's own rule: a model shared with the agents gets their
        # context, whatever RAG_NUM_CTX says (app.llm.factory.num_ctx_for).
        shared = models["rag"]["main"] in {models[role]["main"] for role in ROLES if role != "rag"}
        contexts = {
            "agent_context": defaults["AGENT_NUM_CTX"],
            "document_context": defaults["AGENT_NUM_CTX" if shared else "RAG_NUM_CTX"],
        }
    return {
        "chat": chat,
        "models": models,
        **contexts,
        "embedding": (
            defaults["COHERE_EMBEDDING_MODEL"]
            if provider("EMBEDDING_PROVIDER", "local") == "cohere"
            else local_embedding
        ),
        "reranker": (
            defaults["COHERE_RERANKER_MODEL"]
            if provider("RERANKER_PROVIDER", "local") == "cohere"
            else defaults["RAG_RERANKER_MODEL"]
        ),
        "speech": {
            "none": None,
            "local": defaults.get("SPEECH_MODEL"),
            "groq": defaults.get("GROQ_SPEECH_MODEL"),
        }[speech],
    }


def packages(root: Path) -> dict[str, str]:
    text = (root / "backend/requirements.txt").read_text(encoding="utf-8")
    pins = dict(re.findall(r"^([A-Za-z0-9_-]+)(?:\[[^\]]*\])?==([^\s;#]+)", text, re.MULTILINE))
    pins = {name.lower(): version for name, version in pins.items()}
    return {name: pins[name] for name in PACKAGES if name in pins}


def images(root: Path) -> list[str]:
    """The ready-made images it runs beside, with their digests."""

    found: set[str] = set()
    for path in ("compose.yaml", "compose.prod.yaml", "monitoring", "llmops"):
        target = root / path
        for file in [target] if target.is_file() else sorted(target.glob("compose*.yaml")):
            found |= set(
                re.findall(r"^\s+image: (\S+)", file.read_text(encoding="utf-8"), re.MULTILINE)
            )
    return sorted(image for image in found if not image.startswith("nexora-"))


def migrations(root: Path) -> str:
    names = [path.name for path in (root / "backend/migrations/versions").glob("*.py")]
    return max(re.findall(r"_(\d{4})_", " ".join(names)))


def build(root: Path) -> dict[str, Any]:
    load_app(root)

    from app.llm.versions import prompt_versions
    from app.rag.ingestion.chunker import CHUNKER_VERSION
    from app.rag.retrieval.retriever import DocumentRetriever

    defaults = code_defaults()
    prompts = prompt_versions()
    prod = production_providers(root)
    search = {
        name: parameter.default
        for name, parameter in inspect.signature(DocumentRetriever.__init__).parameters.items()
        if name != "self"
    }
    return {
        "version": (root / "VERSION").read_text(encoding="utf-8").strip(),
        "prompt_set": prompts["set"],
        "prompts": {name: value for name, value in sorted(prompts.items()) if name != "set"},
        "setups": {"local": setup(defaults, {}), "production": setup(defaults, prod)},
        "settings": {
            name.lower(): defaults[name] for name in ("LLM_TEMPERATURE", "OLLAMA_REASONING")
        },
        "search": {**search, "chunker": CHUNKER_VERSION},
        "last_migration": migrations(root),
        "packages": packages(root),
        "images": images(root),
    }


def eval_summary(path: Path) -> dict[str, Any]:
    """The scores of `llmops evals` (its summary.json), and what they measured."""

    report = json.loads(path.read_text(encoding="utf-8"))
    suites = {name: report[name] for name in ("routing", "retrieval", "rag")}
    drop = {"per_category", "avg_seconds"}
    return {
        "passed": report["passed"],
        "measured": suites["rag"]["versions"],
        **{
            name: {key: value for key, value in suite["summary"].items() if key not in drop}
            for name, suite in suites.items()
        },
    }


def evals_problems(record: dict[str, Any]) -> list[str]:
    """Why the scores aren't this version's: other prompts, models or search."""

    if "evals" not in record:
        return []
    measured = record["evals"]["measured"]
    local = record["setups"]["local"]
    found = []
    if measured["prompts"] != record["prompt_set"]:
        found.append(f"the evals measured prompts {measured['prompts']}")
    # The scores are of the local models: the names, without the digest.
    for role, model in measured["models"].items():
        if role in local["models"] and model.split("@")[0] != local["models"][role]["main"]:
            found.append(f"the evals measured {role} with {model}")
    # Not reported before 1.1.0.
    for name, value in measured.get("search", {}).items():
        if value != {**record["search"], **local}[name]:
            found.append(f"the evals measured {name} {value}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("write", "check"))
    parser.add_argument("--root", type=Path, default=REPO, help="the release's code")
    parser.add_argument("--commit", help="for a release without a tag")
    parser.add_argument("--evals", type=Path, help="summary.json of `llmops evals`")
    args = parser.parse_args()

    record = build(args.root.resolve())
    path = RECORDS / f"{record['version']}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    if args.command == "write":
        for name in NOT_FROM_CODE:
            if name in saved:
                record[name] = saved[name]
        if args.commit:
            record["commit"] = args.commit
        if args.evals:
            record["evals"] = eval_summary(args.evals)
        # Never keep, or accept, scores of something else.
        if problems := evals_problems(record):
            for problem in problems:
                print(f"::error::{path.name}: {problem}. Run the evals again.")
            return 1
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {path}")
        return 0

    if not saved:
        print(f"::error::{path.name} is missing: run `release_record.py write`.")
        return 1
    # Compared as JSON: a tuple and a list are the same there.
    built = json.loads(json.dumps(record))
    different = [name for name, value in built.items() if saved.get(name) != value]
    for name in different:
        print(f"::error::{path.name}: {name} is not what the code says. Run `write` again.")
    stale = evals_problems(saved)
    for problem in stale:
        print(f"::error::{path.name}: {problem}. Run the evals again.")
    if different or stale:
        return 1
    print(f"{path.name} matches the code.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
