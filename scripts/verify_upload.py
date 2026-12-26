"""Verification script for BookService upload flow."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from src.main import app


def main() -> None:
    text_content = b"Hello world from test book. This is sample content for RAG indexing."

    with TestClient(app) as client:
        response = client.post(
            "/books/upload",
            files={"file": ("test_book.txt", text_content, "text/plain")},
        )
        print("upload status:", response.status_code)
        print("upload body:", response.json())

        if response.status_code != 200:
            sys.exit(1)

        book_id = response.json()["id"]

        get_resp = client.get(f"/books/{book_id}")
        print("get status:", get_resp.status_code)
        assert get_resp.status_code == 200

        list_resp = client.get("/books")
        print("list status:", list_resp.status_code)
        assert list_resp.status_code == 200
        assert any(b["id"] == book_id for b in list_resp.json())

        patch_resp = client.patch(
            f"/books/{book_id}",
            json={"title": "Updated Title", "publisher": "Test Publisher"},
        )
        print("patch status:", patch_resp.status_code)
        assert patch_resp.status_code == 200
        assert patch_resp.json()["title"] == "Updated Title"
        assert patch_resp.json()["publisher"] == "Test Publisher"

        file_path = response.json()["file_location"]
        assert os.path.isfile(file_path), f"File not found: {file_path}"

    import chromadb

    chroma_client = chromadb.PersistentClient(path="./vector_storage")
    collection = chroma_client.get_or_create_collection("books")
    results = collection.get(where={"book_id": book_id}, include=["metadatas"])
    print("chroma chunks:", len(results["ids"]))
    assert len(results["ids"]) > 0, "Expected indexed chunks in Chroma"

    print("All verification checks passed.")


if __name__ == "__main__":
    main()
