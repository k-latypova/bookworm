import os
import re
from collections import defaultdict
from typing import Dict, List, Tuple
from langchain_community.document_loaders import PyPDFLoader, Docx2txtLoader, UnstructuredHTMLLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from functools import cached_property
from langchain_anthropic import ChatAnthropic
from langchain_cohere import CohereRerank
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
import pymupdf

from src.settings import Settings
from src.errors import NoBookContextError


def _chapter_declared_in_chunk(chunk, chapter: dict) -> bool:
    return any(chapter['name'] == line.strip() for line in chunk.page_content.splitlines())


def _roman_to_int(value: str) -> int | None:
    roman = value.strip().upper()
    if not roman:
        return None

    roman_map = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total = 0
    prev = 0
    for ch in reversed(roman):
        current = roman_map.get(ch)
        if current is None:
            return None
        if current < prev:
            total -= current
        else:
            total += current
            prev = current
    return total


def _parse_page_label(page_label: object) -> tuple[str, int | None]:
    if page_label is None:
        return "unknown", None

    if isinstance(page_label, int):
        return "number", page_label

    text = str(page_label).strip()
    if not text:
        return "unknown", None

    lowered = text.lower()
    if lowered == "cover":
        return "cover", None
    if lowered == "backcover":
        return "backcover", None

    if text.isdigit():
        return "number", int(text)

    roman_value = _roman_to_int(text)
    if roman_value is not None:
        return "number", roman_value

    return "unknown", None


def _chunk_belongs_to_chapter(chunk, chapter: dict, first: bool) -> bool:
    page = chunk.metadata.get('page')
    page_label = chunk.metadata.get('page_label')
    start = chapter.get('start')
    end = chapter.get('end')
    if start < page < end:
        return True
    if page  == start and first:
        return True
    if page == start:
        return _chapter_declared_in_chunk(chunk, chapter)
    if page == end:
        return _chapter_declared_in_chunk(chunk, chapter)
    return False
    # page_kind, page = _parse_page_label(chunk.metadata.get('page_label'))
    # chapter_level = chapter.get('level', 1)

    # if page_kind == "cover":
    #     return chapter_level == 1
    # if page_kind == "backcover":
    #     return chapter_level == 1 and chapter.get('end') is None
    # if page_kind != "number":
    #     return _chapter_declared_in_chunk(chunk, chapter)

    # end = chapter.get('end')
    # if end is None:
    #     # last chapter at this level: owns everything from its start page onwards
    #     if page > chapter['start']:
    #         return True
    #     return page == chapter['start'] and _chapter_declared_in_chunk(chunk, chapter)
    # if chapter['start'] < page < end:
    #     return True
    # return page in (chapter['start'], end) and _chapter_declared_in_chunk(chunk, chapter)


class LangchainRAGConfig:
    RERANKER_MODEL = "rerank-v3.5"
    RERANKER_TOP_N = 5
    RETRIEVAL_K = 20
    CHUNK_SIZE = 512
    CHUNK_OVERLAP = 50


class LangchainRAGService:
    def __init__(self, config: LangchainRAGConfig, vector_store, embedding_model, settings: Settings):
        self.config = config
        self.vector_store = vector_store
        self.text_splitter = RecursiveCharacterTextSplitter(chunk_size=self.config.CHUNK_SIZE,
                                                       chunk_overlap=self.config.CHUNK_OVERLAP)
        self.settings = settings
        self.reranker = CohereRerank(
            model=config.RERANKER_MODEL,
            top_n=config.RERANKER_TOP_N,
            cohere_api_key=os.environ.get("COHERE_API_KEY"),
        )
        self.embedding_model = embedding_model

    @cached_property
    def llm(self) -> ChatAnthropic:
        if not self.settings.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY is required for book questions")
        return ChatAnthropic(
            model=self.settings.anthropic_model,
            api_key=self.settings.ANTHROPIC_API_KEY,
            max_tokens=2048,
        )

    @staticmethod
    def _parse_outline_title(value: str | None) -> tuple[str | None, str | None]:
        if not value:
            return None, None

        text = value.strip()
        match = re.match(r"^(\d+(?:\.\d+)*)\s*[-.):]?\s*(.*)$", text)
        if not match:
            return None, text

        number = match.group(1)
        title = match.group(2).strip() or text
        return number, title

    @staticmethod
    def _build_embedding_text(chunk_text: str, chapter_title: str | None, section_title: str | None) -> str:
        context = "From this book"
        if chapter_title:
            context = f"From chapter '{chapter_title}'"
        if section_title:
            context += f", section '{section_title}'"
        return f"{context}:\n\n{chunk_text}"

    @staticmethod
    def _infer_book_title(file_path: str) -> str:
        filename = os.path.splitext(os.path.basename(file_path))[0]
        parts = filename.split("_", 1)
        if len(parts) == 2:
            return parts[1].strip() or filename
        return filename

    async def save_document(self, file_path: str, book_id: int):
        chunks = await self.load_document(file_path)
        for chunk in chunks:
            chunk.metadata["book_id"] = book_id
        await self.vector_store.aadd_documents(chunks, embedding=self.embedding_model)

    async def load_document(self, file_path: str):
        if file_path.endswith(".pdf"):
            chapter_loader = PDFDocumentLoader(
                chunk_size=self.config.CHUNK_SIZE,
                chunk_overlap=self.config.CHUNK_OVERLAP,
            )
            chunks_with_chapter_info = await chapter_loader.process_chunks(file_path)
            chunks = []
            book_title = self._infer_book_title(file_path)
            chapter_chunk_index = defaultdict(int)
            for chunk, chapter_path in chunks_with_chapter_info:
                chapter_number_raw, chapter_title = self._parse_outline_title(chapter_path[0] if chapter_path else None)
                section_number_raw, section_title = self._parse_outline_title(chapter_path[-1] if len(chapter_path) > 1 else None)
                chapter_number = int(chapter_number_raw) if chapter_number_raw and chapter_number_raw.isdigit() else None
                section_number = section_number_raw if section_number_raw and "." in section_number_raw else None

                chapter_key = chapter_number if chapter_number is not None else (chapter_title or "unknown")
                chunk_index_in_chapter = chapter_chunk_index[chapter_key]
                chapter_chunk_index[chapter_key] += 1

                raw_text = chunk.page_content
                chunk.metadata["chapter_path"] = chapter_path
                chunk.metadata["book_title"] = book_title
                chunk.metadata["chapter_number"] = chapter_number
                chunk.metadata["chapter_title"] = chapter_title
                chunk.metadata["section_number"] = section_number
                chunk.metadata["section_title"] = section_title
                chunk.metadata["chunk_index_in_chapter"] = chunk_index_in_chapter
                chunk.metadata["raw_text"] = raw_text
                chunk.page_content = self._build_embedding_text(raw_text, chapter_title, section_title)
                chunks.append(chunk)
            return chunks
        elif file_path.endswith(".docx"):
            loader = Docx2txtLoader(file_path)
        elif file_path.endswith(".html"):
            loader = UnstructuredHTMLLoader(file_path)
        else:
            raise ValueError("Unsupported file type")

        documents = await loader.aload()
        chunks = self.text_splitter.split_documents(documents)
        return chunks

    async def query(self, query_str: str, book_id: int):
        search = {"filter": {"book_id": book_id}, "k": self.config.RETRIEVAL_K}
        # Older indexes store the chapter number only in the embedding text prefix.
        match = re.search(r"\b(?:chapter\s+(\d+)|first\s+chapter)\b", query_str, re.I)
        docs = []
        if match:
            number = int(match.group(1) or 1)
            scoped = {
                **search,
                "filter": {"$and": [{"book_id": book_id}, {"chapter_number": number}]},
            }
            docs = await self.vector_store.as_retriever(search_kwargs=scoped).ainvoke(query_str)
            if not docs:
                prefix = rf"(?i)^From chapter 'Chapter\s+{number}\b"
                scoped = {**search, "where_document": {"$regex": prefix}}
                docs = await self.vector_store.as_retriever(search_kwargs=scoped).ainvoke(query_str)
        if not docs:
            docs = await self.vector_store.as_retriever(search_kwargs=search).ainvoke(query_str)
        if not docs:
            raise NoBookContextError(f"No passages found for book {book_id}. Check its index.")
        docs = await self.reranker.acompress_documents(docs, query_str)
        context = "\n\n".join(doc.page_content for doc in docs).strip()
        if not context:
            raise NoBookContextError(f"No usable passages returned for book {book_id}.")

        prompt = ChatPromptTemplate.from_template(
            "Answer the question based only on the following context:\n\n{context}\n\nQuestion: {question}"
        )
        chain = prompt | self.llm | StrOutputParser()
        return await chain.ainvoke({"context": context, "question": query_str})


class PDFDocumentLoader():
    def __init__(self, chunk_size: int, chunk_overlap: int):
        self.text_splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size,
                                                       chunk_overlap=chunk_overlap)
    def __get_document_tree(self, toc, total_pages: int) -> List[Dict]:
        chapters = []
        current_chapters = {}
        prev_level = None
        for i in toc:
            level, name, page = i
            page = page - 1  # Convert to 0-based index

            # Close all open chapters at deeper levels only when transitioning up
            if prev_level is not None and prev_level > level:
                for lvl in [lvl for lvl in current_chapters if lvl > level]:
                    current_chapters[lvl]['end'] = page
            prev_level = level

            prev_chapter = current_chapters.get(level)
            cur_chapter = {'level': level, 'name': name, 'start': page, 'children': []}
            cur_upper_chapter = current_chapters.get(level - 1)
            if cur_upper_chapter is not None:
                cur_upper_chapter["children"].append(cur_chapter)
            if prev_chapter is not None:
                prev_chapter['end'] = page
            current_chapters[level] = cur_chapter
            if level == 1:
                chapters.append(cur_chapter)

        # Propagate ends to chapters that still lack one (last chapter at each level)
        def _close_chapter(node, fallback_end: int):
            if 'end' not in node:
                node['end'] = fallback_end
            for child in node.get('children', []):
                _close_chapter(child, node['end'])

        book_last_page = total_pages - 1
        for chapter in chapters:
            _close_chapter(chapter, book_last_page)

        return chapters


    async def process_chunks(self, file_path: str) -> List[Tuple]:
        """
        Process the document and return a list of tuples containing chunks and their corresponding chapter information.
        Each tuple contains a chunk and a list of chapter names that the chunk belongs to.

        :param file_path: Path to the document file.
        :return: List of tuples containing chunks and their corresponding chapter information.
        """
        doc = pymupdf.open(file_path)
        toc = doc.get_toc()
        loader = PyPDFLoader(file_path)

        documents = await loader.aload()
        chunks = self.text_splitter.split_documents(documents)
        chapters_tree = self.__get_document_tree(toc, len(doc))
        cur_chapter_idx = 0
        i = 0
        first_chunk = True
        chunks_with_chapter_info = []
        while i < len(chunks):
            chunk = chunks[i]
            cur_chapter = chapters_tree[cur_chapter_idx]
            if cur_chapter['start'] <= chunk.metadata.get('page') <= cur_chapter['end']:
                cur_node = cur_chapter
                current_chapter_list = [cur_chapter['name']]
                
                while cur_node.get('children'):
                    matched = False
                    first_chunk_section = True
                    for child in cur_node['children']:
                        if _chunk_belongs_to_chapter(chunk, child, first_chunk_section):
                            current_chapter_list.append(child['name'])
                            cur_node = child
                            matched = True
                            break
                        first_chunk_section = False
                    if not matched:
                        break
                i += 1
                chunks_with_chapter_info.append((chunk, current_chapter_list))
                first_chunk = False
                continue
            else:
                cur_chapter_idx += 1
                continue

        return chunks_with_chapter_info
                
                
                    

