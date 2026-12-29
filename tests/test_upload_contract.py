from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.dependencies import get_book_service
from src.main import app
from src.services.upload_policy import canonical_extension, compatible_media_type
from src.settings import Settings


def test_upload_contract():
    assert Settings(_env_file=None).max_upload_bytes == 104857600
    for value in (0, -1):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, max_upload_bytes=value)
    for name, media in (
        ("book.PDF", "application/pdf"),
        ("book.DocX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("book.HTML", "text/html; charset=utf-8"),
    ):
        extension = canonical_extension(name)
        assert compatible_media_type(extension, media)
        assert compatible_media_type(extension, "application/octet-stream")
        assert compatible_media_type(extension, None)
    assert not compatible_media_type(".pdf", "text/html")
    assert not compatible_media_type(".exe", "application/octet-stream")


def test_upload_openapi_preserves_validation_response():
    service = AsyncMock()
    with patch.dict(app.dependency_overrides, {get_book_service: lambda: service}), TestClient(app) as client:
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        operation = schema.json()["paths"]["/books/upload"]["post"]
        assert {"200", "400", "413", "415", "422"}.issubset(operation["responses"])
        assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("BookUploadResponse")
        variants = operation["responses"]["422"]["content"]["application/json"]["schema"]["anyOf"]
        assert len(variants) == 2
        response = client.post("/books/upload", files={})
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "file"]
        service.add_book.assert_not_awaited()
