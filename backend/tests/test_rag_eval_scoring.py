"""Scoring rules of the RAG evaluation and the ingestion text fix."""

from app.rag.evaluation.judge import reference_for
from app.rag.evaluation.rag_evaluator import _facts_ok, _forbidden
from app.rag.ingestion.loader import restore_rupee_signs


def test_numbers_match_whole_numbers_only():
    # The real HR-14 miss: "3,00,000" used to match inside "13,00,000".
    assert not _facts_ok("Coverage is ₹13,00,000.", [["3,00,000"]])[0]
    assert _facts_ok("Coverage is ₹3,00,000.", [["3,00,000"]])[0]
    assert not _facts_ok("You get 180 days.", [["18"]])[0]
    assert not _facts_ok("Version 18.5", [["18"]])[0]
    assert _facts_ok("You get 18 days, up to 30.", [["18"], ["30"]])[0]


def test_words_still_match_inside_text():
    assert _facts_ok("Approval from the Department Head is needed.", [["department head"]])[0]


def test_forbidden_phrases():
    assert _forbidden("It is ₹13,00,000.", ["13,00,000"]) == ["13,00,000"]
    assert _forbidden("It is ₹3,00,000, not 13 lakh.", ["13,00,000"]) == []


def test_rupee_glyph_restored_before_amounts_only():
    assert restore_rupee_signs("insurance: I3,00,000 annual") == "insurance: ₹3,00,000 annual"
    assert restore_rupee_signs("Item I12,500.50") == "Item ₹12,500.50"
    for text in ("I 3 days", "Policy I5", "PII3,00,000", "I think 3,00,000"):
        assert restore_rupee_signs(text) == text


def test_judge_reference_text():
    assert "not contain" in reference_for({"query": "q", "answerable": False})
    assert (
        reference_for({"query": "q", "must_include": [["18"], ["30"]]})
        == "The answer must state: 18; 30"
    )
    assert reference_for({"query": "q", "reference": "Exactly this."}) == "Exactly this."
