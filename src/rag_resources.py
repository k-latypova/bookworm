"""One lazy LangChain resource owner per FastAPI lifespan."""

import asyncio
from contextvars import Context

from src.errors import SearchUnavailableError
from src.message_logging import current_trace


class RAGResources:
    def __init__(self):
        self.embedding = None
        self.client = None
        self._task = None
        self._closed = False
        self._close_task = None

    async def get(self, factory, settings):
        if self._closed:
            raise SearchUnavailableError()
        # This check and publication run without an await on the app event loop.
        # A fresh context prevents the first request trace from being retained.
        if self._task is not None and self._task.done():
            self._clear_failure(self._task)
        if self._task is None:
            access = "initialize"
            self._task = asyncio.create_task(
                asyncio.to_thread(factory, settings, self), context=Context()
            )
            self._task.add_done_callback(self._clear_failure, context=Context())
        else:
            access = "reuse" if self._task.done() else "wait"
        if trace := current_trace.get():
            trace.resource_access = access
        try:
            async with asyncio.timeout(settings.rag_init_timeout_seconds):
                service = await asyncio.shield(self._task)
        except TimeoutError as exc:
            raise SearchUnavailableError() from exc
        if self._closed:
            raise SearchUnavailableError()
        return service

    def _clear_failure(self, task):
        if task.cancelled() or task.exception() is not None:
            if self._task is task:
                self._task = None

    async def aclose(self):
        if self._close_task is None:
            self._closed = True
            self._close_task = asyncio.create_task(self._close(), context=Context())
        await asyncio.shield(self._close_task)

    async def _close(self):
        task, self._task = self._task, None
        try:
            if task is not None:
                await asyncio.gather(task, return_exceptions=True)
                if not task.cancelled() and task.exception() is None:
                    await task.result().aclose()
        finally:
            self.embedding = None
            if self.client is not None:
                client, self.client = self.client, None
                await asyncio.to_thread(client.close)
