"""Tests for PDFDocumentLoader.process_chunks and its helpers."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from langchain_core.documents import Document

from src.agents.langchain_rag_service import (
    PDFDocumentLoader,
    _chapter_declared_in_chunk,
    _chunk_belongs_to_chapter,
    _parse_page_label,
)


# ── helpers ───────────────────────────────────────────────────────────────────

def make_chunk(page: int | str, content: str) -> Document:
    metadata = {"page_label": str(page)}
    if isinstance(page, int):
        metadata["page"] = page
    return Document(page_content=content, metadata=metadata)


def make_chapter(name: str, start: int, end: int = None, children: list = None) -> dict:
    ch = {"name": name, "start": start, "children": children or []}
    if end is not None:
        ch["end"] = end
    return ch


def make_loader(chunks: list) -> PDFDocumentLoader:
    """PDFDocumentLoader with text_splitter mocked to return pre-built chunks."""
    loader = PDFDocumentLoader(chunk_size=512, chunk_overlap=50)
    loader.text_splitter = MagicMock()
    loader.text_splitter.split_documents.return_value = chunks
    return loader


def patch_io(toc: list, loader_instance=None):
    """Context manager pair that patches pymupdf.open and PyPDFLoader."""
    mock_doc = MagicMock()
    mock_doc.get_toc.return_value = toc
    mock_doc.__len__ = MagicMock(return_value=100)
    mock_pymupdf = MagicMock(return_value=mock_doc)

    if loader_instance is None:
        loader_instance = MagicMock()
        loader_instance.aload = AsyncMock(return_value=[])
    mock_pdf_loader = MagicMock(return_value=loader_instance)

    return (
        patch("src.agents.langchain_rag_service.pymupdf.open", mock_pymupdf),
        patch("src.agents.langchain_rag_service.PyPDFLoader", mock_pdf_loader),
    )


# ── _chapter_declared_in_chunk ────────────────────────────────────────────────

class TestChapterDeclaredInChunk:
    def test_title_is_its_own_line(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "Some intro text\nChapter 1\nMore text here")
        assert _chapter_declared_in_chunk(c, ch) is True

    def test_title_only_content(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "Chapter 1")
        assert _chapter_declared_in_chunk(c, ch) is True

    def test_title_with_surrounding_whitespace_stripped(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "  Chapter 1  \nsome content")
        assert _chapter_declared_in_chunk(c, ch) is True

    def test_title_inline_not_own_line(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "This covers Chapter 1 content and more")
        assert _chapter_declared_in_chunk(c, ch) is False

    def test_title_partial_match_different_chapter(self):
        # "Chapter 1" must not match a line that says "Chapter 10"
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "Chapter 10\nsome content")
        assert _chapter_declared_in_chunk(c, ch) is False

    def test_empty_content(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "")
        assert _chapter_declared_in_chunk(c, ch) is False

    def test_title_on_last_line(self):
        ch = make_chapter("Conclusion", 80, 90)
        c = make_chunk(80, "previous section ends here\nConclusion")
        assert _chapter_declared_in_chunk(c, ch) is True


# ── _chunk_belongs_to_chapter ─────────────────────────────────────────────────

class TestChunkBelongsToChapter:
    def test_page_strictly_inside(self):
        ch = make_chapter("Chapter 1", 10, 30)
        assert _chunk_belongs_to_chapter(make_chunk(20, "content"), ch, first=True) is True

    def test_page_before_chapter(self):
        ch = make_chapter("Chapter 1", 10, 30)
        assert _chunk_belongs_to_chapter(make_chunk(5, "content"), ch, first=True) is False

    def test_page_after_chapter(self):
        ch = make_chapter("Chapter 1", 10, 30)
        assert _chunk_belongs_to_chapter(make_chunk(35, "content"), ch, first=True) is False

    def test_start_page_with_title_declared(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "preamble\nChapter 1\nfirst paragraph")
        assert _chunk_belongs_to_chapter(c, ch, first=False) is True

    def test_start_page_without_title(self):
        # boundary page but title not declared as its own line → does not belong
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "leftover text from previous chapter")
        assert _chunk_belongs_to_chapter(c, ch, first=False) is False

    def test_start_page_first_chunk_always_belongs(self):
        # first=True: first chunk on start page belongs without title check
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(10, "leftover text from previous chapter")
        assert _chunk_belongs_to_chapter(c, ch, first=True) is True

    def test_end_page_with_title_declared(self):
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(30, "last paragraph\nChapter 1\nend note")
        assert _chunk_belongs_to_chapter(c, ch, first=True) is True

    def test_end_page_without_title(self):
        # end-page chunk without title → does not belong (belongs to next chapter)
        ch = make_chapter("Chapter 1", 10, 30)
        c = make_chunk(30, "just a trailing paragraph")
        assert _chunk_belongs_to_chapter(c, ch, first=True) is False

    def test_single_page_chapter_with_title(self):
        ch = make_chapter("Intro", 5, 5)
        c = make_chunk(5, "Intro\nsome text")
        assert _chunk_belongs_to_chapter(c, ch, first=False) is True

    def test_single_page_chapter_without_title(self):
        ch = make_chapter("Intro", 5, 5)
        c = make_chunk(5, "some text without the title")
        assert _chunk_belongs_to_chapter(c, ch, first=False) is False

    def test_last_chapter_strictly_inside(self):
        # All chapters now have an explicit end; page strictly inside → belongs
        ch = make_chapter("Last Chapter", 50, 99)
        assert _chunk_belongs_to_chapter(make_chunk(55, "content"), ch, first=True) is True

    def test_last_chapter_before_start(self):
        ch = make_chapter("Last Chapter", 50, 99)
        assert _chunk_belongs_to_chapter(make_chunk(40, "content"), ch, first=True) is False

    def test_last_chapter_on_start_with_title(self):
        ch = make_chapter("Last Chapter", 50, 99)
        assert _chunk_belongs_to_chapter(make_chunk(50, "Last Chapter\ntext"), ch, first=False) is True

    def test_last_chapter_on_start_without_title(self):
        ch = make_chapter("Last Chapter", 50, 99)
        assert _chunk_belongs_to_chapter(make_chunk(50, "unrelated text"), ch, first=False) is False


class TestParsePageLabel:
    def test_parse_arabic_label(self):
        assert _parse_page_label("25") == ("number", 25)

    def test_parse_roman_label(self):
        assert _parse_page_label("xiv") == ("number", 14)

    def test_parse_cover(self):
        assert _parse_page_label("Cover") == ("cover", None)

    def test_parse_backcover(self):
        assert _parse_page_label("BackCover") == ("backcover", None)

    def test_parse_unknown(self):
        assert _parse_page_label("appendix_label") == ("unknown", None)


# ── process_chunks ─────────────────────────────────────────────────────────────

class TestProcessChunks:
    @pytest.mark.asyncio
    async def test_all_chunks_in_middle_of_chapter(self):
        # Three chunks clearly inside Chapter 1 (pages 12, 15, 25)
        toc = [(1, "Chapter 1", 10), (1, "Chapter 2", 30)]
        chunks = [make_chunk(12, "a"), make_chunk(15, "b"), make_chunk(25, "c")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunk, ["Chapter 1"]) for chunk in chunks]

    @pytest.mark.asyncio
    async def test_chunks_advance_through_multiple_chapters(self):
        # chunk(15) → ch1, chunk(35) → ch2; function must advance chapter index
        toc = [(1, "Chapter 1", 10), (1, "Chapter 2", 30), (1, "Chapter 3", 50)]
        chunks = [make_chunk(15, "in ch1"), make_chunk(35, "in ch2")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 1"]), (chunks[1], ["Chapter 2"])]

    @pytest.mark.asyncio
    async def test_front_matter_before_first_chapter(self):
        chunks = [
            make_chunk(0, "Cover"),
            make_chunk(1, "Abstract\nFirst chapter text"),
            make_chunk(2, "More chapter text"),
        ]
        loader = make_loader(chunks)
        p1, p2 = patch_io([(1, "Abstract", 2)])
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [
            (chunks[0], []),
            (chunks[1], ["Abstract"]),
            (chunks[2], ["Abstract"]),
        ]

    @pytest.mark.asyncio
    async def test_document_without_outline(self):
        chunks = [make_chunk(0, "Cover"), make_chunk(1, "Page text")]
        loader = make_loader(chunks)
        p1, p2 = patch_io([])
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunk, []) for chunk in chunks]

    @pytest.mark.asyncio
    async def test_exhausted_chapter_tree(self):
        chunks = [make_chunk(0, "Chapter 1"), make_chunk(2, "Unassigned text")]
        loader = make_loader(chunks)
        p1, p2 = patch_io([(1, "Chapter 1", 1)])
        # Simulate incomplete outline coverage within a readable PDF.
        with p1, p2, patch.object(
            loader, "_PDFDocumentLoader__get_document_tree",
            return_value=[make_chapter("Chapter 1", 0, 1)],
        ):
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 1"]), (chunks[1], [])]

    @pytest.mark.asyncio
    async def test_invalid_page_metadata_preserves_text_and_cursor(self):
        chunks = [
            make_chunk(0, "Chapter 1"),
            make_chunk("unknown", "Missing physical page"),
            make_chunk(-1, "Negative page"),
            make_chunk(100, "Page outside document"),
            make_chunk(1, "Chapter content"),
        ]
        loader = make_loader(chunks)
        p1, p2 = patch_io([(1, "Chapter 1", 1)])
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [
            (chunks[0], ["Chapter 1"]),
            (chunks[1], []),
            (chunks[2], []),
            (chunks[3], []),
            (chunks[4], ["Chapter 1"]),
        ]

    @pytest.mark.asyncio
    async def test_unusable_outline_destinations_are_ignored(self):
        chunks = [make_chunk(0, "Front matter"), make_chunk(1, "Chapter 1"), make_chunk(2, "Text")]
        loader = make_loader(chunks)
        toc = [
            (1, "External link", -1),
            (1, "Chapter 1", 2),
            (1, "Invalid destination", 101),
        ]
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], []), (chunks[1], ["Chapter 1"]), (chunks[2], ["Chapter 1"])]

    @pytest.mark.asyncio
    async def test_empty_chunk_list(self):
        toc = [(1, "Chapter 1", 1), (1, "Chapter 2", 20)]
        loader = make_loader([])
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == []

    @pytest.mark.asyncio
    async def test_boundary_start_page_with_title_declared(self):
        # Chapter 1 starts at zero-based page 9, with its title on its own line.
        toc = [(1, "Chapter 1", 10), (1, "Chapter 2", 30)]
        chunks = [make_chunk(9, "preamble\nChapter 1\nfirst content")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 1"])]

    @pytest.mark.asyncio
    async def test_boundary_page_advances_to_next_chapter(self):
        # Page index 14 is on the end boundary of ch1 and the start
        # boundary of ch2 (title declared) → must advance past ch1 to ch2
        toc = [(1, "Chapter 1", 10), (1, "Chapter 2", 15), (1, "Chapter 3", 30)]
        chunks = [make_chunk(14, "Chapter 2\nopening paragraph")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 2"])]

    @pytest.mark.asyncio
    async def test_chunk_in_only_chapter(self):
        toc = [(1, "Only Chapter", 10)]
        chunks = [make_chunk(15, "inside the only chapter")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Only Chapter"])]

    @pytest.mark.asyncio
    async def test_nested_chapter_inner_loop(self):
        # chunk(15) belongs to Chapter 1 which has children; inner traversal
        # should drill down to Section 1.1 without raising
        toc = [
            (1, "Chapter 1", 10),
            (2, "Section 1.1", 12),
            (2, "Section 1.2", 20),
            (1, "Chapter 2", 30),
        ]
        chunks = [make_chunk(15, "section content")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 1", "Section 1.1"])]

    @pytest.mark.asyncio
    async def test_chunk_on_shared_transition_page(self):
        # Page index 29 is end of ch1 and start of ch2.
        # Chunk carries ch2's title → should be assigned to ch2.
        toc = [(1, "Chapter 1", 10), (1, "Chapter 2", 30), (1, "Chapter 3", 50)]
        chunks = [make_chunk(29, "Chapter 2\nopening content")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 2"])]

    @pytest.mark.asyncio
    async def test_multiple_chunks_on_same_page(self):
        # Two chunks on page 15 (large page split by the text splitter)
        toc = [(1, "Chapter 1", 10), (1, "Chapter 2", 30)]
        chunks = [make_chunk(15, "first half"), make_chunk(15, "second half")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunk, ["Chapter 1"]) for chunk in chunks]

    @pytest.mark.asyncio
    async def test_shared_page_transition_remains_active(self):
        toc = [(1, "Chapter 1", 1), (1, "Chapter 2", 3)]
        chunks = [
            make_chunk(1, "Earlier text"),
            make_chunk(2, "End of Chapter 1"),
            make_chunk(2, "Chapter 2\nOpening paragraph"),
            make_chunk(2, "Continuation without a heading"),
            make_chunk(3, "Next page"),
        ]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [
            (chunk, ["Chapter 1" if i < 2 else "Chapter 2"])
            for i, chunk in enumerate(chunks)
        ]

    @pytest.mark.asyncio
    async def test_shared_page_without_heading_keeps_previous_chapter(self):
        toc = [(1, "Chapter 1", 1), (1, "Chapter 2", 3)]
        chunks = [make_chunk(2, "Ambiguous text"), make_chunk(3, "Next page")]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == [(chunks[0], ["Chapter 1"]), (chunks[1], ["Chapter 2"])]

    @pytest.mark.asyncio
    async def test_nested_sections_share_page_and_keep_their_own_cursor(self):
        toc = [
            (1, "Chapter 1", 1),
            (2, "Section 1.1", 2),
            (3, "Topic A", 2),
            (3, "Topic B", 3),
            (2, "Section 1.2", 3),
            (2, "Section 1.3", 3),
            (1, "Chapter 2", 5),
            (2, "Section 2.1", 5),
        ]
        chunks = [
            make_chunk(0, "Chapter introduction"),
            make_chunk(1, "Topic A\nFirst text"),
            make_chunk(2, "Trailing text"),
            make_chunk(2, "Topic B\nNew topic"),
            make_chunk(2, "Topic continuation"),
            make_chunk(2, "Section 1.2\nNew section"),
            make_chunk(2, "Section 1.3\nNext section"),
            make_chunk(2, "Section continuation"),
            make_chunk(4, "Chapter 2\nSection 2.1\nOpening text"),
            make_chunk(4, "New chapter continuation"),
        ]
        paths = [
            ["Chapter 1"],
            ["Chapter 1", "Section 1.1", "Topic A"],
            ["Chapter 1", "Section 1.1", "Topic A"],
            ["Chapter 1", "Section 1.1", "Topic B"],
            ["Chapter 1", "Section 1.1", "Topic B"],
            ["Chapter 1", "Section 1.2"],
            ["Chapter 1", "Section 1.3"],
            ["Chapter 1", "Section 1.3"],
            ["Chapter 2", "Section 2.1"],
            ["Chapter 2", "Section 2.1"],
        ]
        loader = make_loader(chunks)
        p1, p2 = patch_io(toc)
        with p1, p2:
            result = await loader.process_chunks("fake.pdf")
        assert result == list(zip(chunks, paths))


# ── __get_document_tree end-assignment ────────────────────────────────────────

class TestGetDocumentTree:
    """Tests that every chapter node receives an 'end' value."""

    def _call(self, toc, total_pages):
        loader = PDFDocumentLoader(chunk_size=512, chunk_overlap=50)
        return loader._PDFDocumentLoader__get_document_tree(toc, total_pages)

    def test_last_level1_chapter_gets_book_end(self):
        # Chapter 2 is the last entry; its end must equal total_pages - 1
        toc = [(1, "Chapter 1", 1), (1, "Chapter 2", 10)]
        tree = self._call(toc, total_pages=20)
        assert tree[1]["end"] == 19

    def test_intermediate_level1_chapter_gets_next_chapter_start(self):
        toc = [(1, "Chapter 1", 1), (1, "Chapter 2", 10), (1, "Chapter 3", 20)]
        tree = self._call(toc, total_pages=30)
        assert tree[0]["end"] == 9   # Chapter 1 ends where Chapter 2 starts
        assert tree[1]["end"] == 19  # Chapter 2 ends where Chapter 3 starts
        assert tree[2]["end"] == 29  # Chapter 3 ends at last page

    def test_last_section_inherits_parent_end(self):
        # Section 1.2 is the last child of Chapter 1; it should inherit Chapter 1's end
        toc = [
            (1, "Chapter 1", 1),
            (2, "Section 1.1", 2),
            (2, "Section 1.2", 6),
            (1, "Chapter 2", 10),
        ]
        tree = self._call(toc, total_pages=20)
        ch1 = tree[0]
        assert ch1["end"] == 9
        sec_1_2 = ch1["children"][1]
        assert sec_1_2["end"] == 9  # inherits Chapter 1's end

    def test_transition_from_level2_to_level1_closes_last_section(self):
        # When we move from Section 1.2 (level 2) to Chapter 2 (level 1),
        # Section 1.2 must get end = start of Chapter 2 (1-based page 10 → 0-based 9)
        toc = [
            (1, "Chapter 1", 1),
            (2, "Section 1.1", 2),
            (2, "Section 1.2", 6),
            (1, "Chapter 2", 10),
        ]
        tree = self._call(toc, total_pages=20)
        sec_1_2 = tree[0]["children"][1]
        assert sec_1_2["end"] == 9

    def test_every_node_has_end_in_deep_tree(self):
        toc = [
            (1, "Ch 1", 1),
            (2, "Sec 1.1", 2),
            (3, "Sub 1.1.1", 3),
            (3, "Sub 1.1.2", 5),
            (2, "Sec 1.2", 7),
            (1, "Ch 2", 10),
        ]
        tree = self._call(toc, total_pages=15)

        def assert_has_end(node):
            assert "end" in node, f"Node '{node['name']}' missing 'end'"
            for child in node.get("children", []):
                assert_has_end(child)

        for chapter in tree:
            assert_has_end(chapter)

    def test_single_chapter_no_sections(self):
        toc = [(1, "Only Chapter", 1)]
        tree = self._call(toc, total_pages=10)
        assert tree[0]["end"] == 9

    def test_page_numbers_are_converted_to_zero_based(self):
        toc = [(1, "Chapter 1", 1), (1, "Chapter 2", 11)]
        tree = self._call(toc, total_pages=20)
        assert tree[0]["start"] == 0
        assert tree[0]["end"] == 10
        assert tree[1]["start"] == 10

    def test_closed_descendants_keep_their_end_when_new_branch_opens(self):
        toc = [
            (1, "Chapter 1", 1),
            (2, "Section 1.1", 2),
            (3, "Topic 1", 3),
            (2, "Section 1.2", 5),
            (1, "Chapter 2", 10),
            (2, "Section 2.1", 11),
            (3, "Topic 2", 12),
            (1, "Chapter 3", 15),
        ]
        tree = self._call(toc, total_pages=20)
        assert tree[0]["children"][0]["end"] == 4
        assert tree[0]["children"][0]["children"][0]["end"] == 4
        assert tree[0]["children"][1]["end"] == 9
        assert tree[1]["children"][0]["children"][0]["end"] == 14
        assert tree[2]["end"] == 19

    def test_invalid_parent_does_not_attach_children_to_previous_chapter(self):
        toc = [
            (1, "Chapter 1", 1),
            (1, "External link", -1),
            (2, "Unrelated section", 5),
            (1, "Chapter 2", 10),
        ]
        tree = self._call(toc, total_pages=20)
        assert tree[0]["children"] == []
        assert tree[0]["end"] == 9
        assert tree[1]["start"] == 9
