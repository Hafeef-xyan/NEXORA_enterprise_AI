# Format retrieved documents into structured context for the answer generator.
def format_context(documents):

    context_parts = []

    for index, document in enumerate(documents, start=1):

        source = (
            document.metadata.get("document_name")
            or document.metadata.get("source_path")
            or document.metadata.get("source")
            or "Unknown source"
        )

        page_number = document.metadata.get("page_number")
        if page_number is None:
            raw_page = document.metadata.get("page")
            page_number = (
                int(raw_page) + 1
                if raw_page is not None
                else "Unknown page"
            )

        context_parts.append(
            f"[Source {index}]\n"
            f"Document: {source}\n"
            f"Page: {page_number}\n\n"
            f"Content:\n"
            f"{document.page_content}"
        )

    return "\n\n".join(context_parts)