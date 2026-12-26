from llama_index.core import SimpleDirectoryReader
from llama_index.core.ingestion import IngestionPipeline
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.vector_stores.types import BasePydanticVectorStore


class RAGConfig:
    vector_store_path = "./vector_storage"
    collection_name = "books"
    chunk_size = 512
    chunk_overlap = 50


class RAGPipeline:
    def __init__(
        self,
        embeddings_model,
        config: RAGConfig,\
        vector_store: BasePydanticVectorStore,
    ):
        self.embeddings_model = embeddings_model
        self.vector_store = vector_store
        self.pipeline = IngestionPipeline(
            transformations=[
                SentenceSplitter(
                    chunk_size=config.chunk_size,
                    chunk_overlap=config.chunk_overlap,
                ),
                self.embeddings_model,
            ],
            vector_store=self.vector_store,
        )

    async def process_document(self, file_path: str, book_id: int) -> None:
        reader = SimpleDirectoryReader(input_files=[file_path])
        new_docs = await reader.aload_data()
        for doc in new_docs:
            doc.metadata["book_id"] = book_id
        await self.pipeline.arun(documents=new_docs)
