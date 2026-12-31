"""Each listed source says which "Source N" citations came from it.

The answer model sees the retrieved passages numbered from 1
(context_formatter.py) and cites them as "Source N"; the sources list
has one entry per document page. passages links the two.

No models: retrieval and the answer model are replaced.
"""

import asyncio
import re
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage

from app.agents.knowledge_agent import build_knowledge_agent
from app.api.deps import get_current_user
from app.api.rate_limit import chat_limiter
from app.main import create_app
from app.rag.generation.context_formatter import format_context
from app.rag.retrieval import pipeline as retrieval_pipeline
from app.rag.retrieval.pipeline import RetrievalPipeline
from app.services import audit_service
from app.services.rag_service import RAGService
from tests.conftest import make_user


def chunk(name: str, page: int, text: str) -> Document:
    return Document(
        page_content=text,
        metadata={
            "document_name": name,
            "source_path": f"nexora_internal/hr/{name}",
            "page_number": page,
            "category": "hr",
        },
    )


# In ranking order: two passages from page 1 of the leave policy, with
# a handbook passage between them.
RANKED = [
    chunk("Leave_Policy.pdf", 1, "Employees get 24 days of annual leave."),
    chunk("Employee_Handbook.pdf", 4, "Leave requests go through the HR portal."),
    chunk("Leave_Policy.pdf", 1, "Up to 6 unused days carry over."),
    chunk("Leave_Policy.pdf", 2, "Sick leave needs a certificate after 2 days."),
]

ANSWER = (
    "Employees get 24 days of annual leave [Source 1], requested through "
    "the HR portal [Source 2]. Up to 6 unused days carry over [Source 3]."
)


class FakeRetriever:
    def __init__(self, top_k: int = 5):
        pass

    def retrieve(self, query, permissions, skipped=None):
        return [
            Document(page_content=document.page_content, metadata=dict(document.metadata))
            for document in RANKED
        ]


class FakeGeneration:
    """Answers with ANSWER and keeps the context the model would see."""

    def __init__(self):
        self.context = ""

    def run(self, question, documents):
        self.context = format_context(documents)
        return ANSWER

    async def arun(self, question, documents, config=None):
        return self.run(question, documents)


class FakeRAGService(RAGService):
    """The real query flow over fake retrieval and a fixed answer."""

    def __init__(self, monkeypatch):
        monkeypatch.setattr(retrieval_pipeline, "DocumentRetriever", FakeRetriever)
        self.retrieval_pipeline = RetrievalPipeline()
        self.generation_pipeline = FakeGeneration()


@pytest.fixture
def service(monkeypatch):
    return FakeRAGService(monkeypatch)


@pytest.fixture
def no_audit(monkeypatch):
    async def audit_event(*args, **kwargs):
        pass

    monkeypatch.setattr(audit_service, "record_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(audit_service, "audit_event", audit_event)


def test_each_page_lists_the_source_numbers_of_its_passages(service):
    result = service.query("annual leave", ["knowledge:read"])

    assert [
        (source["document_name"], source["page_number"], source["passages"])
        for source in result["sources"]
    ] == [
        ("Leave_Policy.pdf", 1, [1, 3]),
        ("Employee_Handbook.pdf", 4, [2]),
        ("Leave_Policy.pdf", 2, [4]),
    ]


def test_passage_numbers_match_the_context_the_model_saw(service):
    result = service.query("annual leave", ["knowledge:read"])

    seen = {
        int(number): (document, page)
        for number, document, page in re.findall(
            r"\[Source (\d+)\]\nDocument: (.+)\nPage: (.+)\n",
            service.generation_pipeline.context,
        )
    }

    # Every passage is listed once, under the page it came from.
    listed = sorted(n for source in result["sources"] for n in source["passages"])
    assert listed == sorted(seen) == list(range(1, result["retrieved_count"] + 1))
    for source in result["sources"]:
        for number in source["passages"]:
            assert seen[number] == (source["document_name"], str(source["page_number"]))


def test_query_endpoint_returns_typed_sources_and_grounding(service, no_audit):
    @asynccontextmanager
    async def lifespan(app):
        app.state.rag_service = service
        yield

    app = create_app(lifespan)
    app.dependency_overrides[get_current_user] = lambda: make_user("hr")
    chat_limiter.reset()

    with TestClient(app) as client:
        response = client.post("/api/v1/rag/query", json={"query": "annual leave"})

    chat_limiter.reset()
    assert response.status_code == 200
    body = response.json()
    assert body["grounding"] == {
        "grounded": True,
        "unknown_citations": [],
        "unsupported_numbers": [],
    }
    assert body["retrieved_count"] == 4
    assert body["sources"][0] == {
        "document_name": "Leave_Policy.pdf",
        "source_path": "nexora_internal/hr/Leave_Policy.pdf",
        "page_number": 1,
        "category": "hr",
        "passages": [1, 3],
    }


def test_knowledge_agent_gives_chat_answers_the_passage_numbers(service, no_audit):
    agent = build_knowledge_agent(service)
    state = {
        "messages": [HumanMessage(content="How much annual leave do I get?")],
        "task": "annual leave",
        "user_id": "pytest-hr",
        "role": "hr",
        "permissions": ["knowledge:read"],
    }

    result = asyncio.run(agent.ainvoke(state))
    knowledge = result["domain_results"]["knowledge"]

    assert knowledge["grounded"] is True
    assert [source["passages"] for source in knowledge["sources"]] == [[1, 3], [2], [4]]
