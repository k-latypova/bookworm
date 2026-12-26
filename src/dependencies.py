import asyncio
import os
from enum import Enum

import httpx
from chromadb.errors import ChromaError

from dotenv import load_dotenv


# # Read .env file manually to set HF_TOKEN
# env_path = os.path.join(os.path.dirname(__file__), '..', '.env')
# try:
#     with open(env_path, 'r') as f:
#         for line in f:
#             if line.startswith('HF_TOKEN='):
#                 token = line.strip().split('=',1)[1]
#                 os.environ['HF_TOKEN'] = token
#                 break
# except FileNotFoundError:
#     pass

from functools import lru_cache

from fastapi import Depends
from neo4j import Driver, GraphDatabase
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from sqlalchemy.ext.asyncio import AsyncSession

from src.errors import SearchUnavailableError
from src.db.book_repository import BooksRepository
from src.db.message_repository import MessagesRepository
from src.db.session import get_db
from src.db.vector_store import create_chroma_vector_store
from src.services.books_service import BookService
from src.services.messages_service import MessagesService
from src.services.rag_pipeline import RAGConfig, RAGPipeline
from src.settings import Settings, get_settings
from llama_index.core import Settings as LlamaSettings
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings


load_dotenv()


class RAGBackend(str, Enum):
    LLAMAINDEX = "llamaindex"
    LANGCHAIN = "langchain"


class RAGServiceFactory:
    @staticmethod
    def create(backend: RAGBackend, settings: Settings):
        if backend == RAGBackend.LANGCHAIN:
            from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService
            embedding_model = HuggingFaceEmbeddings(model_name="BAAI/bge-small-en-v1.5")
            try:
                vector_store = Chroma(
                    collection_name=settings.vector_collection_name,
                    host=settings.chroma_host,
                    port=settings.chroma_port,
                    persist_directory=None if settings.chroma_host else settings.vector_store_path,
                    embedding_function=embedding_model,
                )
            except (ValueError, ChromaError, httpx.HTTPError, OSError) as exc:
                # Chroma wraps connection failures in ValueError during startup.
                raise SearchUnavailableError() from exc
            return LangchainRAGService(LangchainRAGConfig(), vector_store, embedding_model, settings)

        config = RAGConfig()
        config.vector_store_path = settings.vector_store_path
        config.collection_name = settings.vector_collection_name
        return RAGPipeline(
            embeddings_model=LlamaSettings.embed_model,
            config=config,
            vector_store=get_vector_store(),
        )


@lru_cache
def get_neo4j_driver() -> Driver:
    return GraphDatabase.driver(
        os.environ["NEO4J_URI"],
        auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"]),
    )


@lru_cache
def _get_embeddings_model():
    return HuggingFaceEmbedding(model_name="BAAI/bge-small-en-v1.5")


def get_vector_store():
    settings = get_settings()
    return create_chroma_vector_store(
        settings.vector_store_path,
        settings.vector_collection_name, 
    )

@lru_cache
def build_rag_pipeline() -> RAGPipeline:
    settings = get_settings()
    config = RAGConfig()
    config.vector_store_path = settings.vector_store_path
    config.collection_name = settings.vector_collection_name
    vector_store = get_vector_store()
    return RAGPipeline(
        embeddings_model=LlamaSettings.embed_model,
        config=config,
        vector_store=vector_store,
    )


def get_book_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BookService:
    repo = BooksRepository(db)
    rag = RAGServiceFactory.create(RAGBackend(settings.rag_backend), settings)
    return BookService(repo, settings, rag)


def get_messages_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessagesService:
    async def create_rag():
        try:
            async with asyncio.timeout(settings.rag_init_timeout_seconds):
                return await asyncio.to_thread(
                    RAGServiceFactory.create, RAGBackend(settings.rag_backend), settings
                )
        except TimeoutError as exc:
            raise SearchUnavailableError() from exc

    return MessagesService(
        messages_repo=MessagesRepository(db),
        books_repo=BooksRepository(db),
        create_rag=create_rag,
    )
