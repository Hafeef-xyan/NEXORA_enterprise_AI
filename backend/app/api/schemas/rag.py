from pydantic import BaseModel, Field


class RAGQueryRequest(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Question to search in the NEXORA knowledge base",
    )


class DocumentSource(BaseModel):
    """A company document page used for the answer."""

    document_name: str | None
    source_path: str | None
    page_number: int | None
    category: str | None
    passages: list[int] = Field(
        default=[],
        description=(
            'The "Source N" numbers the answer can cite for this page: the '
            "passages from it that the answer was written from, numbered "
            "from 1 in the order the answer model saw them. Empty for "
            "answers saved before passages were recorded."
        ),
    )


class Grounding(BaseModel):
    """Deterministic check of the answer against the retrieved passages
    (app/guardrails/grounding.py)."""

    grounded: bool
    unknown_citations: list[int] = Field(
        default=[],
        description='"Source N" citations to passages the answer was not given.',
    )
    unsupported_numbers: list[str] = Field(
        default=[],
        description="Numbers in the answer found in neither the passages nor the question.",
    )


class RAGQueryResponse(BaseModel):
    query: str
    answer: str
    retrieved_count: int
    grounding: Grounding
    sources: list[DocumentSource]


class DocumentFolder(BaseModel):
    """A knowledge-base folder the caller may search."""

    folder: str
    # "internal" (company-wide) or "department" (a domain's procedures).
    access_level: str
    required_permission: str
