import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from llama_index.core import Settings

from src.controllers.book_controller import router as book_router
from src.controllers.message_contract import message_request_id
from src.controllers.messages_controller import router as messages_router
from src.rag_resources import RAGResources
from src.settings import get_settings
from src.dependencies import _get_embeddings_model

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.files_path, exist_ok=True)
    os.makedirs(settings.vector_store_path, exist_ok=True)
    if settings.rag_backend == "llamaindex":
        Settings.embed_model = _get_embeddings_model()
    app.state.rag_resources = RAGResources()
    try:
        yield
    finally:
        await app.state.rag_resources.aclose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.middleware("http")(message_request_id)
app.include_router(book_router)
app.include_router(messages_router)
