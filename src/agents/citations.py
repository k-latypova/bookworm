"""Build source references from retrieved documents, never model-supplied metadata."""

import re
from collections.abc import Sequence

from langchain_core.documents import Document

from src.services.models import Citation, RAGAnswer

MARKER = re.compile(r"\[(\d+)\](?!\()")


def build_sources(documents: Sequence[Document], book_id: int) -> list[Citation]:
    sources = []
    seen = set()
    for doc in documents:
        metadata = doc.metadata
        if metadata.get("book_id", book_id) != book_id:
            continue
        passage = metadata.get("raw_text") or doc.page_content
        if not isinstance(passage, str) or not passage.strip():
            continue
        page = metadata.get("page")
        page = page + 1 if type(page) is int and page >= 0 else None
        key = (page, passage)
        if key in seen:
            continue
        seen.add(key)
        path = metadata.get("chapter_path")
        # Older Chroma collections may contain stringified lists.
        path = path if isinstance(path, list) and all(isinstance(p, str) for p in path) else []
        chapter = metadata.get("chapter_title") or (path[0] if path else None)
        section = metadata.get("section_title") or (path[-1] if len(path) > 1 else None)
        sources.append(Citation(
            source_id=len(sources) + 1,
            passage=passage,
            page=page,
            page_label=str(metadata["page_label"]) if metadata.get("page_label") is not None else None,
            chapter_title=chapter if isinstance(chapter, str) else None,
            section_title=section if isinstance(section, str) else None,
            chapter_path=path,
        ))
    return sources


def cited_answer(text: str, sources: Sequence[Citation]) -> RAGAnswer:
    by_id = {source.source_id: source for source in sources}
    referenced = set()

    def resolve(match):
        source_id = int(match.group(1))
        if source_id not in by_id:
            return ""
        referenced.add(source_id)
        return match.group(0)

    cleaned = MARKER.sub(resolve, text).strip()
    return RAGAnswer(
        text=cleaned,
        citations=[source for source in sources if source.source_id in referenced],
    )
