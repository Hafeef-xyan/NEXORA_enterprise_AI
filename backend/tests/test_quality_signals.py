"""LLMOps quality signals: trace steps, guardrail and agent metrics, the
document index record, and the one-command evals. No database, model or
Langfuse needed: each test fakes the piece it doesn't exercise."""

import json
from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import StructuredTool, ToolException
from prometheus_client import REGISTRY

from app.cli import llmops
from app.core import metrics, tracing
from app.core.logging import request_id_var
from app.database.models import DocumentIndexRun
from app.rag.embeddings import MODEL_NAME as EMBEDDING_MODEL
from app.rag.evaluation import retrieval_evaluator
from app.rag.ingestion import pipeline, runs


def value(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# --- Trace steps (tracing.observe) ----------------------------------------


class FakeSpan:
    def __init__(self, log, fail_update=False):
        self.log = log
        self.fail_update = fail_update

    def update(self, **kwargs):
        if self.fail_update:
            raise RuntimeError("langfuse down")
        self.log.append(("update", kwargs))


class FakeClient:
    def __init__(self, fail_start=False, fail_update=False, current_trace=None):
        self.log: list = []
        self.fail_start = fail_start
        self.fail_update = fail_update
        self.current_trace = current_trace

    def get_current_trace_id(self):
        return self.current_trace

    @contextmanager
    def start_as_current_observation(self, **kwargs):
        if self.fail_start:
            raise RuntimeError("langfuse down")
        self.log.append(("start", kwargs))
        yield FakeSpan(self.log, self.fail_update)
        self.log.append(("end", kwargs["name"]))


@pytest.fixture
def in_request():
    token = request_id_var.set("req-observe")
    yield
    request_id_var.reset(token)


@pytest.fixture
def traced(monkeypatch, in_request):
    def install(client):
        monkeypatch.setattr(tracing, "_client", client)
        monkeypatch.setattr(tracing, "trace_id_for", lambda seed: f"trace-{seed}")
        return client

    return install


def test_trace_steps_do_nothing_when_tracing_is_off(in_request):
    with tracing.observe("document_search", "retriever", {"query": "q"}) as record:
        record({"documents": []})  # no error, nothing sent


def test_a_trace_step_joins_the_request_trace_and_records_its_output(traced):
    client = traced(FakeClient())
    with tracing.observe("document_search", "retriever", {"query": "leave"}) as record:
        record({"documents": [{"source": "leave_policy.pdf"}]})

    (_, start), update, end = client.log
    assert start["name"] == "document_search"
    assert start["as_type"] == "retriever"
    assert start["input"] == {"query": "leave"}
    assert start["trace_context"] == {"trace_id": "trace-req-observe"}
    assert update == ("update", {"output": {"documents": [{"source": "leave_policy.pdf"}]}})
    assert end == ("end", "document_search")


def test_a_trace_step_inside_another_nests_under_it(traced):
    client = traced(FakeClient(current_trace="trace-req-observe"))
    with tracing.observe("rerank"):
        pass
    assert client.log[0][1]["trace_context"] is None


def test_a_trace_step_under_another_tools_span_still_joins_the_request_trace(traced):
    # FastAPI opens an OpenTelemetry span per request, in a trace that
    # Langfuse never receives.
    client = traced(FakeClient(current_trace="fastapi-request-span-trace"))
    with tracing.observe("document_search"):
        pass
    assert client.log[0][1]["trace_context"] == {"trace_id": "trace-req-observe"}


@pytest.mark.parametrize("fault", ["fail_start", "fail_update"])
def test_a_langfuse_error_never_fails_the_step(traced, fault):
    traced(FakeClient(**{fault: True}))
    ran = False
    with tracing.observe("document_search") as record:
        record({"documents": []})
        ran = True
    assert ran


# --- Agent tool loop stops -------------------------------------------------


@pytest.mark.anyio
async def test_a_stopped_tool_loop_is_counted_by_agent(monkeypatch):
    from app.agents import domain_agent

    def broken(start_date: str) -> str:
        """Always fails."""
        raise ToolException("database unavailable")

    tool = StructuredTool.from_function(broken, name="get_branch_revenue")
    calls = iter(range(100))

    def model(role, tools=None):
        if tools:
            # Keeps calling the failing tool with new arguments.
            return RunnableLambda(
                lambda messages: AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": str(n := next(calls)),
                            "name": "get_branch_revenue",
                            "args": {"start_date": f"2017-0{n % 9 + 1}-01"},
                        }
                    ],
                )
            )
        return RunnableLambda(lambda messages: AIMessage(content="I could not get the data."))

    monkeypatch.setattr(domain_agent, "get_llm", model)
    agent = domain_agent.build_domain_agent("finance", [tool])
    before = value("nexora_tool_loop_stops_total", agent="finance")

    result = await agent.ainvoke({"messages": [HumanMessage(content="Revenue?")]})

    assert result["final_response"] == "I could not get the data."
    assert value("nexora_tool_loop_stops_total", agent="finance") == before + 1


# --- Embedding model on every chunk ------------------------------------------


@pytest.fixture
def one_document(monkeypatch, tmp_path):
    """The pipeline over one PDF whose stored chunks are given per test."""

    pdf = tmp_path / "leave_policy.pdf"
    pdf.write_bytes(b"%PDF")
    stored_docs: list[str] = []
    access = SimpleNamespace(required_permission="docs:read", access_level="all", department="hr")

    monkeypatch.setattr(pipeline, "discover_pdf_files", lambda: [pdf])
    monkeypatch.setattr(pipeline, "relative_source_path", lambda path: "hr/leave_policy.pdf")
    monkeypatch.setattr(pipeline, "category_for", lambda path: "hr")
    monkeypatch.setattr(pipeline, "access_for_category", lambda category: access)
    monkeypatch.setattr(pipeline, "document_fingerprint", lambda path: "hash-1")
    monkeypatch.setattr(pipeline, "initialize_vector_store", lambda: object())
    monkeypatch.setattr(pipeline, "_delete_documents", lambda paths: None)

    def store(vector_store, path, document_hash):
        stored_docs.append(path.name)
        return 3

    monkeypatch.setattr(pipeline, "_store_document", store)

    def with_stored(model):
        fingerprint = ("hash-1", "docs:read", "all", "hr", model)
        monkeypatch.setattr(
            pipeline, "_stored_fingerprints", lambda: {"hr/leave_policy.pdf": fingerprint}
        )
        return stored_docs

    return with_stored


def test_documents_embedded_by_the_current_model_are_skipped(one_document):
    stored = one_document(EMBEDDING_MODEL)
    result = pipeline.run_ingestion_pipeline()
    assert result.unchanged == ["hr/leave_policy.pdf"]
    assert stored == []


@pytest.mark.parametrize("old_model", ["BAAI/bge-m3", None])
def test_a_new_embedding_model_re_embeds_the_document(one_document, old_model):
    # None: chunks stored before the model was recorded.
    stored = one_document(old_model)
    result = pipeline.run_ingestion_pipeline()
    assert result.updated == ["hr/leave_policy.pdf"]
    assert stored == ["leave_policy.pdf"]


def test_each_chunk_records_its_embedding_model(monkeypatch, tmp_path):
    from langchain_core.documents import Document
    from langchain_core.embeddings import FakeEmbeddings

    added: list[dict] = []
    store = SimpleNamespace(
        add_embeddings=lambda texts, embeddings, metadatas, ids: added.extend(metadatas)
    )
    monkeypatch.setattr(pipeline, "get_embedding_model", lambda: FakeEmbeddings(size=4))
    monkeypatch.setattr(pipeline, "load_pdf", lambda path, document_hash: (["page"], {}))
    monkeypatch.setattr(
        pipeline,
        "chunk_document",
        lambda pages, metadata: [
            Document(page_content="Leave is 18 days.", metadata={"chunk_id": "c1"})
        ],
    )
    monkeypatch.setattr(pipeline, "_delete_documents", lambda paths: None)
    monkeypatch.setattr(pipeline, "relative_source_path", lambda path: "hr/leave_policy.pdf")

    assert pipeline._store_document(store, tmp_path / "leave_policy.pdf", "hash-1") == 1
    assert {metadata["embedding_model"] for metadata in added} == {EMBEDDING_MODEL}


# --- Reindex record and its retrieval check --------------------------------


def test_the_retrieval_eval_can_skip_questions_whose_documents_are_not_indexed(
    monkeypatch, tmp_path
):
    dataset = tmp_path / "retrieval.json"
    dataset.write_text(
        json.dumps(
            [
                {"id": "R1", "query": "Leave days?", "expected_sources": ["Leave_Policy.pdf"]},
                {"id": "R2", "query": "Overtime?", "expected_sources": ["Overtime_Policy.pdf"]},
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(retrieval_evaluator, "indexed_document_names", lambda: {"leave_policy.pdf"})
    found = SimpleNamespace(metadata={"document_name": "Leave_Policy.pdf"})
    fake_pipeline = SimpleNamespace(run=lambda query, permissions: {"documents": [found]})

    report = retrieval_evaluator.evaluate(dataset, indexed_only=True, pipeline=fake_pipeline)

    assert report["summary"] == {
        "questions": 1,
        "skipped": 1,
        "precision@5": 1.0,
        "source_recall@5": 1.0,
        "mrr": 1.0,
    }


def test_every_reindex_is_recorded_with_its_retrieval_check(monkeypatch):
    saved: list[DocumentIndexRun] = []

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def add(self, row):
            saved.append(row)

        def commit(self):
            pass

        def refresh(self, row):
            pass

    result = pipeline.IngestionResult(
        total_files=3, added=["a.pdf"], unchanged=["b.pdf"], failed=["c.pdf"]
    )
    result.total_chunks_written = 7
    check = {"questions": 5, "skipped": 12, "source_recall@5": 0.9, "mrr": 0.8}
    monkeypatch.setattr(runs, "SessionLocal", Session)
    monkeypatch.setattr(runs, "run_ingestion_pipeline", lambda rebuild: result)
    monkeypatch.setattr(runs, "retrieval_check", lambda: check)

    assert runs.index_and_record() is result

    [run] = saved
    assert run.outcome == "failed"
    assert run.embedding_model == EMBEDDING_MODEL
    assert run.documents == {"added": 1, "updated": 0, "unchanged": 1, "removed": 0, "failed": 1}
    assert run.chunks_written == 7
    assert run.retrieval == check


def test_a_failing_retrieval_check_never_fails_the_reindex(monkeypatch):
    def broken(**kwargs):
        raise RuntimeError("reranker missing")

    monkeypatch.setattr(retrieval_evaluator, "evaluate", broken)
    assert runs.retrieval_check() is None


def collect(monkeypatch, run, chunks):
    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def scalar(self, query):
            return run

    monkeypatch.setattr("app.database.connection.SessionLocal", Session)
    monkeypatch.setattr("app.rag.vector_store.chunks_by_embedding_model", lambda: chunks)
    return {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in metrics.DocumentIndexCollector().collect()
        for sample in family.samples
    }


def test_the_latest_reindex_is_reported_as_metrics(monkeypatch):
    run = DocumentIndexRun(
        finished_at=datetime(2026, 12, 22, 9, 0, tzinfo=UTC),
        outcome="ok",
        documents={"added": 2, "unchanged": 33},
        retrieval={"questions": 17, "source_recall@5": 0.94, "mrr": 0.88},
    )
    samples = collect(monkeypatch, run, {EMBEDDING_MODEL: 290, "unknown": 6})

    assert samples[("nexora_document_index_last_run_success", ())] == 1.0
    assert samples[("nexora_document_index_last_run_timestamp_seconds", ())] == (
        run.finished_at.timestamp()
    )
    assert samples[("nexora_document_index_last_run_documents", (("change", "added"),))] == 2
    assert samples[("nexora_document_index_retrieval_source_recall", ())] == 0.94
    assert samples[("nexora_document_index_retrieval_mrr", ())] == 0.88
    current = (("current", "true"), ("embedding_model", EMBEDDING_MODEL))
    stale = (("current", "false"), ("embedding_model", "unknown"))
    assert samples[("nexora_document_index_chunks", current)] == 290
    assert samples[("nexora_document_index_chunks", stale)] == 6


def test_no_reindex_yet_reports_only_the_chunks(monkeypatch):
    samples = collect(monkeypatch, None, {})
    assert samples == {}


def test_a_database_error_leaves_the_index_metrics_out(monkeypatch):
    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr("app.database.connection.SessionLocal", broken)
    assert list(metrics.DocumentIndexCollector().collect()) == []


# --- One command for every eval --------------------------------------------


REPORTS = {
    "routing": {"summary": {"outcome_accuracy": 0.972, "strategy_accuracy": 1.0}},
    "retrieval": {"summary": {"source_recall@5": 0.94, "mrr": 0.9}},
    "rag": {"summary": {"access_leaks": 0, "answer_fact_accuracy": 0.99}},
}
THRESHOLDS = {
    "routing": {"outcome_accuracy": {"min": 0.96}},
    "retrieval": {"source_recall@5": {"min": 0.9}},
    "rag": {"access_leaks": {"max": 0}, "answer_fact_accuracy": {"min": 0.98}},
}


@pytest.fixture
def evals(monkeypatch, tmp_path):
    versions = {"prompts": "abc", "models": {"supervisor": "qwen3:8b@1"}}
    gate = tmp_path / "gate.json"
    gate.write_text(json.dumps(THRESHOLDS), encoding="utf-8")
    monkeypatch.setattr("app.llm.versions.current_versions", lambda: versions)

    def run(reports):
        monkeypatch.setattr(llmops, "run_suites", lambda judge: json.loads(json.dumps(reports)))
        out = tmp_path / "reports"
        code = llmops.main(["evals", "--out-dir", str(out), "--thresholds", str(gate)])
        return code, out

    return run


def test_one_command_runs_every_eval_writes_reports_and_gates(evals):
    code, out = evals(REPORTS)

    assert code == 0
    for suite in REPORTS:
        report = json.loads((out / f"{suite}.json").read_text(encoding="utf-8"))
        assert report["summary"] == REPORTS[suite]["summary"]
        assert report["versions"]["prompts"] == "abc"
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["passed"] is True
    assert set(summary) == {"passed", "failures", "routing", "retrieval", "rag"}


def test_one_command_fails_when_retrieval_drops(evals):
    worse = json.loads(json.dumps(REPORTS))
    worse["retrieval"]["summary"]["source_recall@5"] = 0.7
    code, out = evals(worse)

    assert code == 1
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["failures"] == ["retrieval: source_recall@5 0.700 is below 0.9"]


@pytest.mark.db
def test_an_index_from_before_the_embedding_model_column_still_opens(monkeypatch):
    from sqlalchemy import text

    from app.database.connection import engine
    from app.rag import vector_store

    table = "pytest_old_chunks"
    monkeypatch.setattr(vector_store, "TABLE_NAME", table)
    with engine.begin() as conn:
        conn.execute(text(f'DROP TABLE IF EXISTS "{table}"'))
        conn.execute(text(f'CREATE TABLE "{table}" (langchain_id uuid, source_path text)'))
    try:
        columns = vector_store._add_new_columns(vector_store._existing_columns())
        assert columns is not None
        assert "embedding_model" in columns
        assert "embedding_model" in (vector_store._existing_columns() or set())
        # Running again changes nothing.
        assert vector_store._add_new_columns(columns) == columns
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP TABLE IF EXISTS "{table}"'))
