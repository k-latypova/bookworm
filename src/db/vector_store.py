from llama_index.vector_stores.chroma import ChromaVectorStore
import chromadb

def create_chroma_vector_store(dir_name, collection_name) -> ChromaVectorStore:
    client = chromadb.PersistentClient(path=dir_name)
    collection = client.get_or_create_collection(collection_name)
    vector_store = ChromaVectorStore(chroma_collection=collection)
    return vector_store
