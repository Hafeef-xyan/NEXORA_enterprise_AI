"""The figures check for data answers: every figure must come from the
data the agent read, allowing for honest rounding."""

from app.guardrails.grounding import check_figures

TOOL = '{"branch": "Kochi Main Branch", "month": "2017-01", "revenue": 2675711.04, "orders": 412}'


def test_exact_and_rounded_figures_are_supported():
    for answer in (
        "Revenue was ₹2,675,711.04 from 412 orders in January 2017.",
        "Revenue was about ₹2,675,711 in January 2017.",
        "Revenue was ₹2.68 million (412 orders).",
        "Revenue was ₹26.76 lakh.",
    ):
        result = check_figures(answer, [TOOL], question="Kochi revenue in January 2017?")
        assert result.grounded, (answer, result.unsupported_numbers)


def test_invented_or_calculated_figures_are_reported():
    result = check_figures(
        "Revenue was ₹2,900,000 from 412 orders, 12.5% up on December.",
        [TOOL],
        question="Kochi revenue in January 2017?",
    )
    assert not result.grounded
    assert result.unsupported_numbers == ["12.5", "2,900,000"]


def test_rounding_must_match_the_claims_precision():
    # 2.6 million is not a rounding of 2,675,711.04 (that's 2.7).
    assert not check_figures("Revenue was 2.6 million.", [TOOL]).grounded
    assert check_figures("Revenue was 2.7 million.", [TOOL]).grounded


def test_dates_and_list_markers_are_not_claims():
    answer = "1. Kochi: 412 orders on 2017-01-31.\n2. Total: ₹2,675,711.04"
    tool = '[{"date": "2017-01-31", "orders": 412, "revenue": 2675711.04}]'
    assert check_figures(answer, [tool]).grounded


def test_an_answer_with_no_figures_is_grounded():
    assert check_figures("There were no orders in that period.", [TOOL]).grounded
