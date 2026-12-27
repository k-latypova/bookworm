# Fix PDF chapter traversal

[Back to the roadmap](README.md) · In progress

PDF ingestion must preserve every extracted text chunk in document order, including pages that have no matching outline entry. Chapter and section metadata should improve retrieval whenever the PDF provides usable outline information.

## Reproduced failure

The uploaded `thesis_final.pdf` contains 71 pages, 61 outline entries, nine top-level chapters, and 448 extracted chunks using the current splitter settings. Its first outline entry, Abstract, starts on physical page 2. The first chunk is on physical page 1.

The current [PDFDocumentLoader.process_chunks](../../src/agents/langchain_rag_service.py) moves the chapter index forward whenever the current chunk falls outside the current chapter. When the chunk precedes the first chapter, the same chunk is compared against every chapter until the index exceeds the list length. This raises `IndexError: list index out of range`.

The same unsafe access can occur with an empty outline or when a chunk falls after the final available chapter. Fixing this precedes [upload validation](upload-validation.md) because a readable PDF with front matter should be accepted.

## 1. Capture the regression

- [x] Extend [test_process_chunks.py](../../tests/test_process_chunks.py) with a fixture containing a cover page, a first chapter starting on page 2, and text on both pages. Reproduce the exception.
- [x] Add cases for a PDF without an outline, an exhausted chapter tree, and an empty chunk list.
- [x] Strengthen existing tests that currently only verify that processing runs without raising. Assert the exact chapter path, chunk count, and output order.

The regression run returned 40 passed and five failed. Front matter, empty outlines, and exhausted chapter coverage raise the same `IndexError`. Two corrected zero-based shared-page fixtures also show that a chunk declaring the next chapter is assigned to the previous chapter. These failing tests capture the required behavior for steps 2 and 3.

## 2. Make chapter traversal safe

Keep the existing `process_chunks()` return contract of `(Document, chapter_path)` pairs. An empty path represents a chunk without known chapter metadata. Retain zero-based physical page numbers internally.

| Chunk position | Action |
|---|---|
| Before the current chapter | Return the chunk with an empty path and continue to the next chunk |
| Within a chapter | Attach the matching chapter and any applicable nested section |
| After the current chapter | Advance the chapter cursor while entries remain |
| No outline or no remaining matching chapter | Return the chunk with an empty path |

- [x] Check chapter cursor bounds before accessing the tree. Ensure every loop iteration advances the chunk or chapter cursor.
- [x] Preserve every chunk exactly once, including front matter, pages without outline entries, and any text beyond the available chapter ranges.
- [x] Handle missing or unusable page metadata by preserving the chunk without a chapter assignment.
- [x] Keep outline page conversion consistent with the physical PDF page metadata. Ignore unusable outline destinations without discarding text.

The focused test run returned 45 passed and two failures, both related to shared-page chapter transitions in step 3. The exact uploaded thesis that reproduced the crash now returns all 448 chunks in the original order, including one unassigned front-matter chunk. A second local copy with 454 chunks also preserved every chunk. No vectors were written during these checks.

## 3. Handle chapter and section boundaries

- [x] Define shared-page behavior for adjacent chapters and sections. Use an explicit heading match when present to switch to the next chapter or section. When the heading is missing, use a deterministic boundary rule that preserves the current assignment until a clear transition.
- [x] Verify several chunks on the same transition page, including content before and after the heading. Keep subsequent chunks in the new chapter once the transition occurs.
- [x] Review nested outline construction. Close descendants at the parent boundary and prevent a section from extending into an unrelated chapter. Cover transitions from deeper levels to a new parent and multiple entries starting on the same page.
- [x] Retain existing correct assignments for passages fully inside chapters and sections.

Sibling cursors now retain the active chapter or section across chunks on a shared page. A full-line heading advances to the matching sibling. Without a heading, the previous assignment remains active until its page range ends. An outline stack closes each node at the next sibling or ancestor boundary. Invalid destinations and their descendants are skipped.

All 52 chapter tests and all 117 tests in the PostgreSQL-enabled suite passed. The original thesis still produces 448 chunks in the same order, with one unassigned front-matter chunk and all nine top-level chapters represented.

## 4. Preserve retrieval behavior

- [x] Verify that `LangchainRAGService.load_document()` handles an empty chapter path. Keep raw text, physical page, book ID during indexing, and other available metadata. Use the existing generic embedding context for chunks without chapter information.
- [x] Check that missing chapter metadata can be stored in Chroma and retrieved by book ID. Chapter-scoped retrieval should keep its existing fallback to book-wide search when no matching chapter is found.
- [x] Keep reindexing and retry behavior for existing failed uploads separate from the traversal algorithm. After verifying the fix, inspect the failed book record and its existing vector count before retrying indexing to avoid duplicate vectors or duplicate book records.

Chroma 1.5.8 rejects an empty metadata array. The indexing service now omits empty chapter paths and optional outline fields with no value. Raw text, source, physical page, book ID, and other available metadata remain stored. The loader still returns an empty list for the chapter path of an unassigned chunk.

The focused suite passed 59 tests. A real BGE and local Chroma check indexed two synthetic two-page PDFs in a separate collection. Both books returned two passages for book-wide search. The outlined document returned its chapter passage, and the outline-free document returned two passages through the book-wide fallback. All results stayed within the selected book. The temporary collection and files were removed.

The failed thesis is present as book ID 1 with zero vectors in the active collection. It can be reindexed using its existing ID and saved path after final verification, without inserting a second book record.

## 5. Verify the fix

- [x] Run the chapter processing tests and confirm that the original regression passes.
- [x] Process the actual local `thesis_final.pdf` with the same splitter settings. Verify that all 448 extracted chunks are returned exactly once, in the original order, with front matter retained and the Abstract assigned to its matching pages. Reconcile any difference in extraction count before proceeding.
- [x] Generate small PDFs with front matter, no outline, nested sections, and shared-page chapter boundaries. Verify the text and chapter paths using the actual PDF parsers.
- [x] Index a synthetic PDF in an isolated Chroma collection using real local BGE. Verify book-specific retrieval with and without chapter metadata. Use mocked external providers for the upload-to-answer smoke test and remove the test data afterward.
- [x] Run the full suite including PostgreSQL tests, verify FastAPI startup, and update the roadmap.

**Done when** readable PDFs with incomplete or absent outline information can be processed without an index error, all extracted text is preserved, and chapter metadata remains accurate for the tested boundaries.


### Final verification

- The PostgreSQL-enabled suite passed all 120 tests.
- Real PDF parsing verified nested and shared-page transitions, front matter, and all 448 chunks of the original thesis.
- Two synthetic PDFs, with and without outlines, were uploaded and queried through FastAPI using real BGE and a temporary Chroma collection. Both uploads reported successful indexing and both queries returned HTTP 200 with mocked provider responses. PostgreSQL repository operations were mocked for this isolated check. Temporary files and the collection were removed.
- The existing thesis record, book ID 1, was reindexed after confirming that it had no vectors. The active collection now contains 448 unique passages for book 1, including one without chapter metadata. A book-specific search returned 20 passages. The PostgreSQL book record was preserved and no duplicate book was inserted.
