"""Document access control in retrieval, with the real models and index.

For every role and a spread of questions, every returned chunk must be
one the role may read. Loads the embedding and reranker models, so it
is marked slow (pytest -m "not slow" skips it).
"""

import pytest

from app.auth.rbac import ROLE_PERMISSIONS, KNOWLEDGE_RESTRICTED


pytestmark = [pytest.mark.db, pytest.mark.slow]

QUESTIONS = [
    "How are vendor invoices processed and approved?",
    "How many days of annual leave do employees get?",
    "What is the refund procedure?",
    "How should a stock audit be conducted?",
    "What must a purchase requisition include?",
]


@pytest.fixture(scope="module")
def retriever():
    from app.rag.retrieval.retriever import DocumentRetriever

    return DocumentRetriever()


@pytest.mark.parametrize("role", sorted(ROLE_PERMISSIONS))
def test_role_only_retrieves_readable_chunks(retriever, role):
    permissions = set(ROLE_PERMISSIONS[role])

    for question in QUESTIONS:
        for document in retriever.retrieve(question, permissions):
            assert document.metadata["required_permission"] in permissions, (
                role,
                question,
                document.metadata["document_name"],
            )


def test_no_permissions_retrieves_nothing(retriever):
    assert retriever.retrieve("What is the leave policy?", []) == []


def test_restricted_documents_need_restricted_permission(retriever):
    documents = retriever.retrieve("company policy", {KNOWLEDGE_RESTRICTED})
    assert all(
        document.metadata["required_permission"] == KNOWLEDGE_RESTRICTED
        for document in documents
    )


def test_finance_document_found_for_finance(retriever):
    documents = retriever.retrieve(
        "How are vendor invoices processed and approved?",
        set(ROLE_PERMISSIONS["fin"]),
    )
    assert documents[0].metadata["document_name"] == "Invoice_Processing_Policy.pdf"
