"""Run from the repository root with python -m scripts.benchmark_rag --book-id 15."""

import argparse
import json
import logging
import os
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from statistics import median
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--book-id", required=True, type=int)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["ANONYMIZED_TELEMETRY"] = "False"

    from langchain_core.messages import AIMessage
    from src import dependencies as deps
    from src.agents import langchain_rag_service as rag
    from src.main import app
    from src.message_logging import logger
    from fastapi.testclient import TestClient

    settings = deps.get_settings().model_copy(update={
        "ANTHROPIC_API_KEY": "benchmark", "COHERE_API_KEY": "benchmark",
    })
    if settings.rag_backend != "langchain" or settings.chroma_host not in {"localhost", "127.0.0.1"}:
        parser.error("Configure a local HTTP Chroma server and the LangChain backend.")

    counts = Counter()
    stages = {}

    class Capture(logging.Handler):
        def emit(self, record):
            event = json.loads(record.getMessage())
            if event["event"] == "stage_finished":
                stages[event["stage"]] = event

    def counted(cls):
        original = cls.__init__

        def init(self, *args, **kwargs):
            original(self, *args, **kwargs)
            counts[cls.__name__] += 1

        return patch.object(cls, "__init__", init)

    async def rerank(self, docs, query):
        if not docs or any(d.metadata.get("book_id") != args.book_id for d in docs):
            raise RuntimeError("Unexpected retrieval results")
        return docs[:5]

    async def generate(self, *args, **kwargs):
        return AIMessage(content="Benchmark answer")

    async def save(self, messages):
        for i, message in enumerate(messages, 1):
            message.id = i
            message.created_at = datetime.now(timezone.utc)
        return messages

    with ExitStack() as stack:
        for cls in (deps.HuggingFaceEmbeddings, deps.Chroma, rag.SingleAttemptCohereClient, rag.ChatAnthropic):
            stack.enter_context(counted(cls))
        stack.enter_context(patch.object(rag.CohereRerank, "acompress_documents", rerank))
        stack.enter_context(patch.object(rag.ChatAnthropic, "ainvoke", generate))
        stack.enter_context(patch.object(deps.BooksRepository, "get_book", return_value=None))
        stack.enter_context(patch.object(deps.MessagesRepository, "add_messages", save))
        stack.enter_context(patch.object(deps.MessagesRepository, "get_recent_messages_by_book", return_value=[]))
        capture = Capture()
        logger.addHandler(capture)
        stack.callback(logger.removeHandler, capture)
        stack.enter_context(patch.dict(app.dependency_overrides, {deps.get_settings: lambda: settings}))
        client = stack.enter_context(TestClient(app))
        question = {"book_id": args.book_id, "text": "What is the main idea of the first chapter?"}
        print("Request init_ms retrieval_ms passages")
        rows = []
        for i in range(11):
            stages.clear()
            client.post("/messages", json=question).raise_for_status()
            row = [stages[k]["duration_ms"] for k in ("rag_init", "retrieval")]
            rows.append(row)
            print(i + 1, *row, stages["retrieval"]["result_count"], flush=True)
        print("Warm medians (ms)", *map(median, zip(*rows[1:])))
        print("Constructions", dict(counts))


if __name__ == "__main__":
    main()
