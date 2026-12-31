"""LLMOps: Langfuse tracing, contact masking, prompt and model versions,
and the eval release gate."""

import asyncio
import json
import os
from typing import ClassVar

import pytest

from app.api.routes import health
from app.cli import llmops
from app.core import tracing
from app.core.tracing import CONTACT_MASK, mask_contact_details
from app.llm import versions

# --- Contact details never reach a trace ------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Mail anita.rao@example.co.in today",
        "Call +91 98470 12345",
        "Call +91-9847012345",
        "Mobile 9847012345.",
        "Supplier line +44 20 7946 0958",
    ],
)
def test_contact_details_are_masked(text):
    masked = mask_contact_details(text)
    assert CONTACT_MASK in masked
    assert "@" not in masked
    assert not any(run in masked for run in ("98470", "9847012345", "7946"))


@pytest.mark.parametrize(
    "text",
    [
        "Revenue was ₹13,00,000 in March",
        "Order 1234567890 shipped on 2017-08-31",
        "Invoice INV-2017-0042 for 45,210.50",
        "Branch 12 had 9 orders",
        "Paid 9847012345.50 in total",
    ],
)
def test_figures_ids_and_dates_are_left_alone(text):
    assert mask_contact_details(text) == text


def test_masking_reaches_nested_values():
    data = {"input": ["write to a@b.com"], "output": {"answer": "ring 9847012345"}, "n": 3}
    assert mask_contact_details(data) == {
        "input": [f"write to {CONTACT_MASK}"],
        "output": {"answer": f"ring {CONTACT_MASK}"},
        "n": 3,
    }


# --- Tracing on and off -----------------------------------------------------


class FakeLangfuse:
    """Stands in for langfuse.Langfuse: records how it was built."""

    instances: ClassVar[list[FakeLangfuse]] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.scores: list[dict] = []
        FakeLangfuse.instances.append(self)

    @staticmethod
    def create_trace_id(*, seed=None):
        return (seed or "random").encode().hex()[:32].ljust(32, "0")

    def create_score(self, **kwargs):
        self.scores.append(kwargs)

    def flush(self):
        pass


@pytest.fixture
def langfuse_settings(monkeypatch):
    monkeypatch.setattr("langfuse.Langfuse", FakeLangfuse)
    monkeypatch.setattr(tracing.settings, "LANGFUSE_ENABLED", True)
    monkeypatch.setattr(tracing.settings, "LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setattr(tracing.settings, "LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setattr(tracing.settings, "LANGFUSE_HOST", "http://langfuse-web:3000")
    FakeLangfuse.instances.clear()
    yield
    tracing._client = None


def test_tracing_is_off_by_default(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    assert tracing.configure_tracing() is False
    assert tracing.trace_id_for("req-1") is None
    assert tracing.callbacks_for("0" * 32) == []
    # Nothing can be sent to LangSmith instead.
    assert os.environ["LANGSMITH_TRACING"] == "false"


def test_tracing_needs_both_keys(langfuse_settings, monkeypatch):
    monkeypatch.setattr(tracing.settings, "LANGFUSE_SECRET_KEY", " ")
    assert tracing.configure_tracing() is False
    assert FakeLangfuse.instances == []


def test_tracing_on_sends_masked_data_to_the_configured_langfuse(langfuse_settings):
    assert tracing.configure_tracing() is True

    kwargs = FakeLangfuse.instances[0].kwargs
    assert kwargs["base_url"] == "http://langfuse-web:3000"
    assert kwargs["public_key"] == "pk-lf-test"
    assert kwargs["environment"] == tracing.settings.ENVIRONMENT
    assert kwargs["mask"](data="a@b.com") == CONTACT_MASK


def test_masking_can_be_turned_off(langfuse_settings, monkeypatch):
    monkeypatch.setattr(tracing.settings, "LANGFUSE_MASK_CONTACT_DETAILS", False)
    tracing.configure_tracing()
    assert FakeLangfuse.instances[0].kwargs["mask"] is None


def test_a_request_keeps_one_trace_id(langfuse_settings):
    tracing.configure_tracing()
    trace_id = tracing.trace_id_for("req-1")

    assert trace_id == tracing.trace_id_for("req-1")
    assert trace_id != tracing.trace_id_for("req-2")
    [handler] = tracing.callbacks_for(trace_id)
    assert handler._trace_context == {"trace_id": trace_id}


def test_scores_go_to_the_trace_with_masked_comments(langfuse_settings):
    tracing.configure_tracing()
    tracing.score_trace(
        "t" * 32, "user_feedback", 0.0, "wrong number, call 9847012345", score_id="feedback-m1-7"
    )

    [score] = FakeLangfuse.instances[0].scores
    assert score["trace_id"] == "t" * 32
    assert score["name"] == "user_feedback"
    assert score["value"] == 0.0
    assert score["score_id"] == "feedback-m1-7"
    assert score["comment"] == f"wrong number, call {CONTACT_MASK}"


def test_a_failing_score_never_fails_the_request(langfuse_settings, monkeypatch):
    tracing.configure_tracing()

    def boom(**_):
        raise RuntimeError("langfuse down")

    monkeypatch.setattr(FakeLangfuse.instances[0], "create_score", boom)
    tracing.score_trace("t" * 32, "user_feedback", 1.0)


# --- Prompt and model versions ----------------------------------------------


def test_every_prompt_has_a_short_stable_version():
    hashes = versions.prompt_versions()

    assert {"supervisor", "result_synthesis", "rag_system", "agent_hr", "set"} <= set(hashes)
    assert all(len(value) == versions.HASH_LENGTH for value in hashes.values())
    versions.prompt_versions.cache_clear()
    assert versions.prompt_versions() == hashes


def test_editing_a_prompt_changes_the_prompt_set(monkeypatch):
    before = versions.prompt_versions()["set"]
    texts = versions.prompt_texts()
    texts["supervisor"] += "\nOne more rule."
    monkeypatch.setattr(versions, "prompt_texts", lambda: texts)
    versions.prompt_versions.cache_clear()
    try:
        after = versions.prompt_versions()
        assert after["set"] != before
        assert after["supervisor"] != before
    finally:
        monkeypatch.undo()
        versions.prompt_versions.cache_clear()


def test_every_serving_role_has_a_model():
    models = versions.serving_models()
    assert set(models) == set(versions.SERVING_ROLES)
    # The health check now also requires the HR agent's model.
    assert models["hr"] in health._required_ollama_models()


def test_answer_versions_name_model_digests_when_known(monkeypatch):
    model = versions.serving_models()["supervisor"]
    monkeypatch.setitem(versions._model_digests, model, "500a1f067a9f")

    record = versions.answer_versions()

    assert record["prompts"] == versions.prompt_versions()["set"]
    assert record["models"]["supervisor"] == f"{model}@500a1f067a9f"


def test_pinned_digests_are_checked(monkeypatch):
    monkeypatch.setattr(
        versions.settings,
        "OLLAMA_MODEL_DIGESTS",
        {"qwen3:8b": "sha256:500a1f067a9fdeadbeef", "phi3:mini": "4f2222927938"},
    )

    assert (
        versions.digest_mismatches({"qwen3:8b": "500a1f067a9f", "phi3:mini": "4f2222927938"}) == []
    )
    assert versions.digest_mismatches({"qwen3:8b": "111111111111"}) == [
        "pinned model phi3:mini is not installed",
        "model qwen3:8b changed: pinned 500a1f067a9f, installed 111111111111",
    ]


def test_readiness_fails_when_a_pinned_model_changed(monkeypatch):
    installed = dict.fromkeys(health._required_ollama_models(), "aaaaaaaaaaaa")

    async def digests():
        return installed

    monkeypatch.setattr(health, "installed_model_digests", digests)
    assert asyncio.run(health._check_ollama())["models"]

    monkeypatch.setattr(
        versions.settings, "OLLAMA_MODEL_DIGESTS", {next(iter(installed)): "bbbbbbbbbbbb"}
    )
    with pytest.raises(RuntimeError, match="changed: pinned bbbbbbbbbbbb"):
        asyncio.run(health._check_ollama())


# --- The eval release gate --------------------------------------------------

VERSIONS = {"prompts": "aaaaaaaaaaaa", "models": {"supervisor": "qwen3:8b@500a1f067a9f"}}


def report(versions=VERSIONS, **summary):
    return {"summary": summary, "versions": versions}


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0.97, 0.97), (3, 3.0), ("9/10", 0.9), ("0/0", 1.0), ("n/a", None), (None, None)],
)
def test_metric_values_are_numbers(value, expected):
    assert llmops.metric_value({"m": value}, "m") == expected


def test_metrics_are_checked_against_min_and_max():
    thresholds = {"outcome_accuracy": {"min": 0.95}, "access_leaks": {"max": 0}}

    passed, failures = llmops.check_report(
        "rag", report(outcome_accuracy=0.97, access_leaks=0), thresholds, VERSIONS
    )
    assert failures == []
    assert len(passed) == 2

    _, failures = llmops.check_report(
        "rag", report(outcome_accuracy=0.9, access_leaks=1), thresholds, VERSIONS
    )
    assert failures == [
        "rag: outcome_accuracy 0.900 is below 0.95",
        "rag: access_leaks 1 is above 0",
    ]


def test_a_missing_metric_fails():
    _, failures = llmops.check_report("routing", report(), {"x": {"min": 1}}, None)
    assert failures == ["routing: x is missing from the report"]


def test_a_report_from_other_versions_fails():
    changed = {"prompts": "bbbbbbbbbbbb", "models": {"supervisor": "qwen3:8b@111111111111"}}

    assert llmops.version_mismatches("rag", VERSIONS, VERSIONS) == []
    problems = llmops.version_mismatches("rag", VERSIONS, changed)
    assert len(problems) == 2
    assert "prompt set aaaaaaaaaaaa" in problems[0]
    assert "supervisor model" in problems[1]
    assert "records no versions" in llmops.version_mismatches("rag", None, VERSIONS)[0]


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_the_gate_exits_1_on_a_failing_or_missing_report(tmp_path, monkeypatch, capsys):
    thresholds = write_json(
        tmp_path / "gate.json",
        {"routing": {"outcome_accuracy": {"min": 0.95}}, "rag": {"access_leaks": {"max": 0}}},
    )
    good = write_json(tmp_path / "routing.json", report(outcome_accuracy=1.0))
    leaky = write_json(tmp_path / "rag.json", report(access_leaks=2))
    clean = write_json(tmp_path / "rag-ok.json", report(access_leaks=0))
    monkeypatch.setattr("app.llm.versions.current_versions", lambda: VERSIONS)

    args = ["gate", "--thresholds", thresholds, "--routing", good]
    assert llmops.main([*args, "--rag", clean]) == 0
    assert "Release gate: passed" in capsys.readouterr().out
    assert llmops.main([*args, "--rag", leaky]) == 1
    # Both suites have thresholds, so both reports are required.
    assert llmops.main(args) == 1
    assert "rag: no report given" in capsys.readouterr().out


def test_the_gate_refuses_reports_of_other_versions(tmp_path, monkeypatch, capsys):
    thresholds = write_json(tmp_path / "gate.json", {"routing": {"outcome_accuracy": {"min": 0}}})
    old = write_json(tmp_path / "routing.json", report(outcome_accuracy=1.0))
    monkeypatch.setattr(
        "app.llm.versions.current_versions", lambda: {**VERSIONS, "prompts": "cccccccccccc"}
    )

    assert llmops.main(["gate", "--thresholds", thresholds, "--routing", old]) == 1
    assert "re-run the evaluator" in capsys.readouterr().out
    assert (
        llmops.main(["gate", "--thresholds", thresholds, "--routing", old, "--skip-version-check"])
        == 0
    )


def test_the_committed_thresholds_name_real_metrics():
    thresholds = json.loads(llmops.GATE_FILE.read_text(encoding="utf-8"))
    known = {
        "routing": {"outcome_accuracy", "strategy_accuracy"},
        "retrieval": {"precision@5", "source_recall@5", "mrr"},
        "rag": {
            "hit@5",
            "mrr",
            "empty_retrievals",
            "access_leaks",
            "generation_errors",
            "answer_fact_accuracy",
            "unanswerable_refused",
            "grounding_flagged",
        },
    }
    assert set(thresholds) == set(known)
    for suite, metrics in thresholds.items():
        assert set(metrics) <= known[suite]
        assert all(set(limit) <= {"min", "max"} and limit for limit in metrics.values())


def test_the_committed_thresholds_hold_the_agreed_release_bar():
    gate = json.loads(llmops.GATE_FILE.read_text(encoding="utf-8"))
    # At least 29 of 30 routing questions; answer facts at least 0.98;
    # never a document a role may not read.
    assert gate["routing"]["outcome_accuracy"]["min"] >= 29 / 30 - 0.01
    assert gate["rag"]["answer_fact_accuracy"]["min"] >= 0.98
    assert gate["rag"]["access_leaks"] == {"max": 0}
    # No placeholder thresholds.
    for suite, metrics in gate.items():
        for name, limit in metrics.items():
            assert limit.get("min") != 0, f"{suite}.{name} has a placeholder minimum"


def test_trace_versions_fit_langfuse_metadata_limits():
    record = versions.trace_versions()

    assert record["prompt_set"] == versions.prompt_versions()["set"]
    assert all(isinstance(value, str) and len(value) <= 200 for value in record.values())


# --- The models an answer really used --------------------------------------


def test_every_model_the_factory_builds_says_its_role_and_name(monkeypatch):
    from app.llm import factory
    from app.llm.answer_models import model_metadata

    monkeypatch.setattr(factory.settings, "GEMINI_API_KEY", "not-a-real-key")
    built = {
        "llama": factory._build_ollama("llama", 4096, "sales"),
        "gpt": factory._build_groq("gpt", "sales", 0),
        "gemini-x": factory._build_gemini("gemini-x", "sales"),
    }
    for name, model in built.items():
        assert model_metadata("sales", name).items() <= model.metadata.items()


def test_the_knowledge_agent_reports_the_search_models_that_ran():
    import asyncio

    from app.agents import knowledge_agent
    from app.llm.answer_models import AnswerModels

    class Service:
        async def aquery(self, *args, **kwargs):
            return {
                "answer": "18 days.",
                "grounding": {"grounded": True},
                "retrieved_count": 1,
                "sources": [],
                "skipped": ["reranker"],
            }

    models = AnswerModels()
    agent = knowledge_agent.build_knowledge_agent(Service())
    asyncio.run(
        agent.ainvoke(
            {"messages": [("user", "leave?")], "task": "leave", "permissions": []},
            config={"callbacks": [models]},
        )
    )
    # Ranking was skipped, so it isn't claimed.
    assert models.used == {"embedding": [versions.search_versions()["embedding"]]}


def test_the_record_holds_the_release_search_and_settings(monkeypatch):
    monkeypatch.setitem(versions._model_digests, "qwen3:8b", "500a1f067a9f")
    record = versions.answer_versions({"sales": ["qwen3:8b", "gemini"]})

    assert record["app"] == versions.settings.APP_VERSION
    assert record["used"] == {"sales": ["qwen3:8b@500a1f067a9f", "gemini"]}
    assert set(record["search"]) == {"embedding", "reranker", "chunker"}
    assert record["settings"]["temperature"] == versions.settings.LLM_TEMPERATURE


@pytest.mark.parametrize("part", ["search", "settings"])
def test_the_gate_refuses_reports_of_other_search_models_or_settings(part):
    current = {**VERSIONS, "search": {"embedding": "a"}, "settings": {"temperature": 0.0}}
    assert llmops.version_mismatches("rag", current, current) == []
    [problem] = llmops.version_mismatches("rag", {**current, part: {"other": 1}}, current)
    assert part in problem
