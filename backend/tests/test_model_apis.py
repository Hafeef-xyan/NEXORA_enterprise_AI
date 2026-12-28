"""The models at Groq and Cohere. Every request is answered here: no test
reaches either API."""

import asyncio
import io
import json
import wave
from types import SimpleNamespace

import groq
import httpx
import numpy as np
import pytest
from langchain_core.documents import Document
from langchain_core.tools import tool
from pydantic import BaseModel, ValidationError

from app.agents.supervisor import RoutingDecision, SequentialHandoffDecision
from app.api.routes import health
from app.core.config import Settings, check_model_keys, settings
from app.llm import factory, groq_status, versions
from app.llm.strict_schema import parser, response_format
from app.rag import cohere
from app.rag.embeddings import CohereEmbeddings
from app.rag.evaluation.judge import JudgeVerdict
from app.rag.ingestion import pipeline, runs
from app.rag.retrieval import retriever as retriever_module
from app.rag.retrieval.reranker import CohereReranker
from app.rag.retrieval.retriever import DocumentRetriever
from app.services import speech_service
from app.services.speech_service import GroqWhisper, SpeechBusyError

ROUTE = {
    "standalone_query": "Revenue in January 2017",
    "needs_clarification": False,
    "clarification_question": None,
    "supported": True,
    "selected_agents": ["sales"],
    "execution_strategy": "single",
    "execution_order": [],
    "reasoning": "Sales owns revenue.",
    "unsupported_response": None,
    "agent_tasks": {
        "sales": "Revenue in January 2017",
        "finance": None,
        "operations": None,
        "inventory": None,
        "hr": None,
        "knowledge": None,
    },
}


# --- Keys ------------------------------------------------------------------


def test_the_api_names_every_missing_key():
    chosen = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://x@db/x",
        LLM_PROVIDER="groq",
        RERANKER_PROVIDER="cohere",
    )
    with pytest.raises(RuntimeError, match="GROQ_API_KEY and COHERE_API_KEY"):
        check_model_keys(chosen)
    check_model_keys(chosen.model_copy(update={"GROQ_API_KEY": "gsk_x", "COHERE_API_KEY": "co"}))


# --- Groq chat models ------------------------------------------------------


@pytest.fixture
def groq_api(monkeypatch):
    """Groq, answering from `replies` (model -> a function of the request)."""

    calls: list[dict] = []
    replies: dict[str, object] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        status, message = replies[body["model"]]
        if status != 200:
            return httpx.Response(status, json={"error": {"message": message}})
        return httpx.Response(
            200,
            json={
                "id": "1",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": message},
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    build = factory.ChatGroq

    def with_transport(**options):
        return build(
            **options,
            http_client=httpx.Client(transport=httpx.MockTransport(handle)),
        )

    monkeypatch.setattr(factory, "ChatGroq", with_transport)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test")
    return SimpleNamespace(calls=calls, replies=replies)


def test_the_router_answers_in_a_schema_groq_enforces(groq_api):
    groq_api.replies["openai/gpt-oss-20b"] = (200, json.dumps(ROUTE))

    decision = factory.get_llm("supervisor", structured_output=RoutingDecision).invoke("hi")

    assert decision.agent_tasks == {"sales": "Revenue in January 2017"}
    [sent] = groq_api.calls
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert sent["reasoning_effort"] == "low"
    assert sent["include_reasoning"] is False
    assert "reasoning_format" not in {k for k, v in sent.items() if v is not None}


def test_over_the_limit_the_second_model_answers_at_once(groq_api):
    groq_api.replies["openai/gpt-oss-120b"] = (429, "Rate limit reached")
    groq_api.replies["openai/gpt-oss-20b"] = (200, "42")

    assert factory.get_llm("sales").invoke("hi").content == "42"
    assert [call["model"] for call in groq_api.calls] == [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
    ]


def test_an_unreadable_answer_goes_to_the_second_model(groq_api):
    groq_api.replies["openai/gpt-oss-20b"] = (200, "not json")
    groq_api.replies["openai/gpt-oss-120b"] = (200, json.dumps(ROUTE))
    model = factory.get_llm("supervisor", structured_output=RoutingDecision)
    assert model.invoke("hi").selected_agents == ["sales"]


def test_groq_failing_counts_as_the_model_being_down(groq_api):
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
        groq_api.replies[model] = (401, "Invalid API Key")
    with pytest.raises(factory.MODEL_DOWN_ERRORS):
        factory.get_llm("sales").invoke("hi")


def test_agents_get_their_tools_and_documents_a_model_that_does_not_think(groq_api):
    @tool
    def revenue(month: str) -> str:
        """Revenue in a month."""
        return month

    groq_api.replies["openai/gpt-oss-120b"] = (200, "ok")
    groq_api.replies["qwen/qwen3.8-27b"] = (200, "ok")
    factory.get_llm("sales", tools=[revenue]).invoke("hi")
    factory.get_llm("rag").invoke("hi")

    agent, documents = groq_api.calls
    assert agent["tools"][0]["function"]["name"] == "revenue"
    assert documents["reasoning_effort"] == "none"
    assert versions.serving_models()["rag"] == "qwen/qwen3.8-27b"


# --- Strict schemas --------------------------------------------------------


def objects(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for value in schema.values():
            yield from objects(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from objects(value)


@pytest.mark.parametrize("model", [RoutingDecision, SequentialHandoffDecision, JudgeVerdict])
def test_schemas_meet_groqs_strict_rules(model):
    schema = response_format(model)["json_schema"]["schema"]
    for found in objects(schema):
        assert found["additionalProperties"] is False
        assert found["required"] == list(found["properties"])


def test_an_open_map_is_refused():
    class Open(BaseModel):
        anything: dict[str, str]

    with pytest.raises(ValueError, match="fixed set of keys"):
        response_format(Open)


def test_a_wrong_answer_is_a_validation_error():
    parse = parser(RoutingDecision)
    for text in ("", "[]", json.dumps({**ROUTE, "execution_strategy": "both"})):
        with pytest.raises(ValidationError):
            parse(SimpleNamespace(text=text))


# --- Cohere ----------------------------------------------------------------


@pytest.fixture
def cohere_api(monkeypatch):
    calls: list[tuple[str, dict]] = []
    answers: list[httpx.Response] = []
    waits: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer co-key"
        calls.append((request.url.path, json.loads(request.content)))
        return answers.pop(0)

    client = httpx.Client(base_url=cohere.BASE_URL, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(cohere, "_client", lambda: client)
    monkeypatch.setattr(cohere, "_last_problem", None)
    monkeypatch.setattr(cohere.time, "sleep", waits.append)
    monkeypatch.setattr(settings, "COHERE_API_KEY", "co-key")
    return SimpleNamespace(calls=calls, answers=answers, waits=waits)


def limited() -> httpx.Response:
    return httpx.Response(429, json={"message": "trial key limit"})


def test_a_question_is_embedded_as_a_query_with_length_one(cohere_api):
    cohere_api.answers.append(httpx.Response(200, json={"embeddings": {"float": [[3.0, 4.0]]}}))
    assert CohereEmbeddings().embed_query("leave?") == pytest.approx([0.6, 0.8])
    [(path, body)] = cohere_api.calls
    assert path == "/v2/embed"
    assert body["input_type"] == "search_query"
    assert body["output_dimension"] == 1024


def test_documents_go_in_batches_and_wait_for_the_limit(cohere_api):
    cohere_api.answers += [
        limited(),
        httpx.Response(200, json={"embeddings": {"float": [[1.0]] * 96}}),
        httpx.Response(200, json={"embeddings": {"float": [[1.0]] * 4}}),
    ]
    assert len(CohereEmbeddings().embed_documents(["text"] * 100)) == 100
    assert [len(body["texts"]) for _, body in cohere_api.calls] == [96, 96, 4]
    assert len(cohere_api.waits) == 1


def test_ranking_keeps_coheres_order_and_scores(cohere_api):
    documents = [Document(page_content="a"), Document(page_content="b")]
    results = [{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.2}]
    cohere_api.answers.append(httpx.Response(200, json={"results": results}))
    ranked = CohereReranker().rerank_with_scores("q", documents)
    assert [(document.page_content, score) for document, score in ranked] == [
        ("b", 0.9),
        ("a", 0.2),
    ]
    assert CohereReranker().rerank_with_scores("q", []) == []


def test_search_goes_on_without_cohere(cohere_api, monkeypatch):
    found = [
        Document(page_content=str(n), metadata={"source_path": "a.pdf", "chunk_index": n})
        for n in range(8)
    ]

    def similarity_search(**_):
        return CohereEmbeddings().embed_query("q")

    monkeypatch.setattr(
        retriever_module,
        "get_vector_store",
        lambda: SimpleNamespace(similarity_search=similarity_search),
    )
    monkeypatch.setattr(retriever_module, "build_reranker", CohereReranker)
    search = DocumentRetriever(top_k=5)
    monkeypatch.setattr(search, "keyword_search", lambda query, permissions: found)
    cohere_api.answers += [limited(), limited()]

    assert search.retrieve("q", ["docs:read"]) == found[:5]
    # Nobody waits while a person is waiting; System health says why.
    assert cohere_api.waits == []
    with pytest.raises(RuntimeError, match="429: trial key limit"):
        asyncio.run(health._check_cohere())


def test_a_failed_embedding_leaves_the_stored_document_alone(cohere_api, monkeypatch, tmp_path):
    deleted = []
    monkeypatch.setattr(pipeline, "get_embedding_model", CohereEmbeddings)
    monkeypatch.setattr(pipeline, "load_pdf", lambda path, document_hash: (["page"], {}))
    monkeypatch.setattr(
        pipeline,
        "chunk_document",
        lambda pages, metadata: [Document(page_content="x", metadata={"chunk_id": "c1"})],
    )
    monkeypatch.setattr(pipeline, "_delete_documents", deleted.append)
    monkeypatch.setattr(pipeline, "relative_source_path", lambda path: "hr/leave.pdf")
    cohere_api.answers.append(httpx.Response(401, json={"message": "invalid api token"}))

    with pytest.raises(cohere.CohereError, match="invalid api token"):
        pipeline._store_document(None, tmp_path / "leave.pdf", "hash")
    assert deleted == []


def test_indexing_with_cohere_skips_the_retrieval_check(monkeypatch):
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "cohere")
    monkeypatch.setattr(runs, "run_ingestion_pipeline", lambda rebuild: pipeline.IngestionResult())
    monkeypatch.setattr(runs, "retrieval_check", lambda: pytest.fail("spends API calls"))
    recorded = []
    monkeypatch.setattr(runs, "record_run", lambda *args: recorded.append(args))
    runs.index_and_record()
    assert recorded[0][2] is None


# --- Hold-to-talk ----------------------------------------------------------


def whisper(status, body, calls=None):
    def handle(request):
        if calls is not None:
            calls.append(request.content)
        return httpx.Response(status, json=body)

    return GroqWhisper(
        groq.Groq(
            api_key="x",
            max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(handle)),
        )
    )


SPEECH = np.full(16_000, 0.5, np.float32)


def test_groq_hears_the_words_and_not_the_noise():
    calls = []
    segments = [
        {"text": " Revenue in Kochi?", "no_speech_prob": 0.01},
        {"text": " Thank you.", "no_speech_prob": 0.95},
    ]
    listener = whisper(200, {"text": "x", "segments": segments}, calls)
    assert listener.transcribe(SPEECH, ["Kochi"]) == "Revenue in Kochi?"
    assert b"about Kochi" in calls[0]
    assert listener.transcribe(np.zeros(16_000, np.float32), []) == ""
    assert len(calls) == 1


def test_groq_over_its_limit_is_busy():
    with pytest.raises(SpeechBusyError):
        whisper(429, {"error": {"message": "limit"}}).transcribe(SPEECH, [])


def test_the_recording_sent_is_the_one_heard():
    data = speech_service.write_wav(SPEECH)
    with wave.open(io.BytesIO(data)) as recording:
        assert recording.getnframes() == 16_000
    assert speech_service.read_wav(data) == pytest.approx(SPEECH, abs=1e-3)


# --- Readiness -------------------------------------------------------------


def test_readiness_checks_only_the_providers_in_use(monkeypatch):
    assert set(health._model_checks()) == {"ollama"}
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "RERANKER_PROVIDER", "cohere")
    assert set(health._model_checks()) == {"groq", "cohere"}


def test_readiness_names_a_model_groq_no_longer_has(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")

    async def available():
        return {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}

    monkeypatch.setattr(groq_status, "available_models", available)
    with pytest.raises(RuntimeError, match=r"not offered by Groq: qwen/qwen3\.8-27b"):
        asyncio.run(health._check_groq())
