"""Opt-in integration test using local PostgreSQL, Chroma, and BGE."""

import json
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import chromadb
import httpx
import pymupdf
import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src import dependencies as deps
from src.agents import langchain_rag_service as rag
from src.main import app


def synthetic_pdf(chapters):
    with pymupdf.open() as pdf:
        outline = []
        for number, (title, content) in enumerate(chapters, 1):
            page = pdf.new_page()
            heading = f"{number}. {title}"
            page.insert_text((72, 72), heading)
            page.insert_text((72, 100), content)
            outline.append([1, heading, number])
        pdf.set_toc(outline)
        return pdf.tobytes()


def input_fields(prompt):
    messages = prompt.to_messages()
    assert [message.type for message in messages] == ["system", "human"]
    system, human = [message.content for message in messages]
    _, data = human.split("Conversation history (JSON):\n", 1)
    if "Rewrite the latest user question" in system:
        history, question = data.split("\n\nLatest question: ", 1)
        return {"stage": "rewrite", "history": json.loads(history), "question": question}
    history, rest = data.split("\n\nRetrieved book passages:\n", 1)
    passages, rest = rest.split("\n\nCurrent question:\n", 1)
    question, search_query = rest.split("\n\nInterpreted search query:\n", 1)
    return {
        "stage": "generation", "history": json.loads(history), "question": question,
        "context": passages, "search_query": search_query,
    }


@pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_TESTS") != "1" or os.getenv("RUN_RAG_INTEGRATION_TESTS") != "1",
    reason="Needs local PostgreSQL, Chroma, and cached BGE weights",
)
@pytest.mark.asyncio
async def test_conversation_survives_restart_and_stays_within_book(tmp_path, caplog):
    base = deps.get_settings()
    assert base.rag_backend == "langchain"
    assert base.chroma_host in {"127.0.0.1", "localhost"}
    name = "bookai_verify_" + uuid4().hex
    uploads = TemporaryDirectory(dir=tmp_path)
    settings = base.model_copy(update={
        "files_path": uploads.name,
        "vector_collection_name": name,
        "ANTHROPIC_API_KEY": "integration-test",
        "COHERE_API_KEY": "integration-test",
        "chat_history_max_messages": 8,
        "chat_history_max_chars_per_message": 2000,
    })
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    calls = []
    rerank_calls = []
    first = "What is aurora?"
    followup = "What are its limitations?"
    after_restart = "Give me an example."
    other = "What is cedar?"
    rewrites = {
        followup: "What are the limitations of aurora in chapter 1?",
        after_restart: "Give an example of aurora from chapter 1.",
    }
    answers = {
        first: "Aurora is a fictional data store. [1]",
        followup: "Aurora has a single replica. [1]",
        after_restart: "Aurora can store a small catalog. [1]",
        other: "Cedar is a fictional tree. [1]",
    }

    async def generate(self, prompt, *args, **kwargs):
        fields = input_fields(prompt)
        calls.append(fields)
        if fields["stage"] == "rewrite":
            return AIMessage(content=rewrites[fields["question"]])
        return AIMessage(content=answers[fields["question"]])

    async def rerank(self, docs, query):
        rerank_calls.append((query, [doc.metadata["book_id"] for doc in docs]))
        topic = "cedar" if query == other else "aurora"
        selected = [doc for doc in docs if topic in doc.page_content.lower()]
        assert selected
        return selected

    def expected_history(*questions):
        return [
            item
            for question in questions
            for item in (
                {"author": "user", "text": question},
                {"author": "chat", "text": answers[question]},
            )
        ]

    async def ask(client, book_id, question, previous):
        start = len(calls)
        response = await client.post("/messages", json={"book_id": book_id, "text": question})
        assert response.status_code == 200, response.text
        pair = response.json()
        assert pair[0]["citations"] == []
        assert len(pair[1]["citations"]) == 1
        citation = pair[1]["citations"][0]
        assert citation["source_id"] == 1 and citation["page"] == 1
        assert citation["chapter_title"] == ("Cedar" if question == other else "Aurora")
        assert ("cedar" if question == other else "aurora") in citation["passage"].lower()
        assert [(m["author"], m["text"], m["book_id"]) for m in pair] == [
            ("user", question, book_id), ("chat", answers[question], book_id)
        ]
        new_calls = calls[start:]
        assert [c["stage"] for c in new_calls] == (["rewrite", "generation"] if previous else ["generation"])
        assert all(c["history"] == previous for c in new_calls)
        assert all(c["question"] == question for c in new_calls)
        effective_query = rewrites[question] if previous else question
        assert new_calls[-1]["search_query"] == effective_query
        assert rerank_calls[-1][0] == effective_query
        assert set(rerank_calls[-1][1]) == {book_id}
        assert ("cedar" if question == other else "aurora") in new_calls[-1]["context"].lower()
        if previous:
            assert "unrelated" not in new_calls[-1]["context"].lower()

        events = [
            json.loads(record.getMessage())
            for record in caplog.records
            if record.name == "bookworm.messages"
        ]
        events = [event for event in events if event["request_id"] == response.headers["X-Request-ID"]]
        stages = [event["stage"] for event in events if event["event"] == "stage_finished"]
        assert stages[:3] == ["book_lookup", "history_lookup", "rag_init"]
        history_event = next(event for event in events if event.get("stage") == "history_lookup")
        assert history_event["result_count"] == len(previous)
        if previous:
            assert stages[3] == "query_rewrite"
            rewrite_event = next(event for event in events if event.get("stage") == "query_rewrite")
            assert rewrite_event["input_count"] == len(previous)
        else:
            assert "query_rewrite" not in stages
        assert events[-1]["persistence"] == "committed"
        assert events[-1]["status_code"] == 200
        assert question not in "\n".join(json.dumps(event) for event in events)

    async def assert_saved(client, book_id, expected):
        response = await client.get("/messages", params={"book_id": book_id, "page_size": 20})
        assert response.status_code == 200
        data = response.json()
        assert data["total_items"] == len(expected)
        assert [{key: item[key] for key in ("author", "text")} for item in data["items"]] == expected
        for item in data["items"]:
            if item["author"] == "user":
                assert item["citations"] == []
            else:
                assert len(item["citations"]) == 1
                assert item["citations"][0]["page"] == 1

    try:
        async with engine.connect() as conn:
            # One connection owns the temporary tables across new request sessions
            # and app lifespans. Independent identity columns avoid live sequences.
            await conn.execute(text("SET search_path TO pg_temp"))
            for table in ("books", "messages"):
                await conn.execute(text(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING INDEXES)"))
                await conn.execute(text(f"ALTER TABLE pg_temp.{table} ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY"))
            await conn.execute(text("ALTER TABLE pg_temp.messages ADD FOREIGN KEY (book_id) REFERENCES pg_temp.books(id)"))
            await conn.commit()

            async def isolated_db():
                async with AsyncSession(conn, expire_on_commit=False) as session:
                    yield session

            overrides = {deps.get_settings: lambda: settings, deps.get_db: isolated_db}
            with (
                patch.dict(app.dependency_overrides, overrides),
                patch.object(rag.CohereRerank, "acompress_documents", rerank),
                patch.object(rag.ChatAnthropic, "ainvoke", generate),
            ):
                async with app.router.lifespan_context(app):
                    first_owner = app.state.rag_resources
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                        assert (await client.get("/openapi.json")).status_code == 200
                        upload = await client.post("/books/upload", files={
                            "file": ("aurora.pdf", synthetic_pdf([
                                ("Aurora", "Aurora has a single replica and can store a small catalog."),
                                ("Unrelated", "Unrelated material about planets."),
                            ]), "application/pdf"),
                        })
                        assert upload.status_code == 200 and upload.json()["indexed"] is True, upload.text
                        book_id = upload.json()["id"]
                        upload = await client.post("/books/upload", files={
                            "file": ("cedar.pdf", synthetic_pdf([
                                ("Cedar", "Cedar is a fictional tree."),
                            ]), "application/pdf"),
                        })
                        assert upload.status_code == 200 and upload.json()["indexed"] is True, upload.text
                        other_id = upload.json()["id"]
                        assert other_id != book_id
                        await ask(client, book_id, first, [])
                        await ask(client, book_id, followup, expected_history(first))
                        await assert_saved(client, book_id, expected_history(first, followup))
                        await ask(client, other_id, other, [])
                        await assert_saved(client, other_id, expected_history(other))
                        assert first_owner.client.get_collection(name).count() == 3

                async with app.router.lifespan_context(app):
                    assert app.state.rag_resources is not first_owner
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                        await assert_saved(client, book_id, expected_history(first, followup))
                        assert app.state.rag_resources.embedding is None
                        await ask(client, book_id, after_restart, expected_history(first, followup))
                        await assert_saved(client, book_id, expected_history(first, followup, after_restart))
                        await assert_saved(client, other_id, expected_history(other))
    finally:
        try:
            client = chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)
            try:
                if name in [collection.name for collection in client.list_collections()]:
                    client.delete_collection(name)
            finally:
                client.close()
        finally:
            try:
                await engine.dispose()
            finally:
                uploads.cleanup()
