from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from src.dependencies import get_messages_service
from src.errors import BookNotFoundError, NoBookContextError
from src.main import app


@pytest.fixture
def service():
    mock = AsyncMock()
    app.dependency_overrides[get_messages_service] = lambda: mock
    try:
        yield mock
    finally:
        app.dependency_overrides.pop(get_messages_service)


@pytest.fixture
def client(service):
    with TestClient(app) as test_client:
        yield test_client


def test_openapi_contract(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    responses = response.json()["paths"]["/messages"]["post"]["responses"]
    assert set(responses) == {"200", "404", "409", "422", "500", "502", "503", "504"}
    for status, spec in responses.items():
        assert spec["headers"]["X-Request-ID"]["schema"]["format"] == "uuid"
        media = spec["content"]["application/json"]
        if status == "200":
            assert media["schema"]["type"] == "array"
            assert len(media["example"]) == 2
        elif status == "422":
            assert media["schema"]["$ref"].endswith("/HTTPValidationError")
            assert isinstance(media["example"]["detail"], list)
        else:
            assert isinstance(media["example"]["detail"], str)


def test_success_preserves_text_and_assigns_unique_ids(client, service):
    service.process_new_message.return_value = [
        dict(id=i, book_id=15, author=author, text="example", created_at="2026-01-01T12:00:00Z")
        for i, author in enumerate(("user", "chat"), 1)
    ]
    payload = {"book_id": 15, "text": "  A question?\n"}
    ids = set()
    for _ in range(2):
        response = client.post("/messages", json=payload, headers={"X-Request-ID": "untrusted"})
        assert response.status_code == 200
        assert [m["author"] for m in response.json()] == ["user", "chat"]
        ids.add(UUID(response.headers["X-Request-ID"]))
    assert len(ids) == 2
    assert service.process_new_message.await_args.args[0].text == payload["text"]


@pytest.mark.parametrize("fields", [{}, {"text": ""}, {"text": " \t\n"}])
def test_invalid_question(client, service, fields):
    response = client.post("/messages", json={"book_id": 15, **fields})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "text"]
    assert UUID(response.headers["X-Request-ID"])
    service.process_new_message.assert_not_awaited()


@pytest.mark.parametrize("error,status", [(BookNotFoundError, 404), (NoBookContextError, 409)])
def test_domain_error(client, service, error, status):
    service.process_new_message.side_effect = error("example")
    response = client.post("/messages", json={"book_id": 15, "text": "Question?"})
    assert response.status_code == status
    assert response.json() == {"detail": "example"}
    assert UUID(response.headers["X-Request-ID"])


def test_dependency_failure(client, caplog):
    def fail():
        raise RuntimeError("sensitive diagnostic")

    app.dependency_overrides[get_messages_service] = fail
    response = client.post("/messages", json={"book_id": 15, "text": "Question?"})
    assert response.status_code == 500
    assert response.json() == {"detail": "Unable to process the message."}
    assert response.headers["X-Request-ID"] in caplog.text
    assert "sensitive diagnostic" not in caplog.text
