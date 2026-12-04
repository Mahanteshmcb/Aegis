import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.middleware import setup_custom_middleware


def test_http_logs_are_structured_correlated_and_do_not_include_request_secrets(caplog):
    app = FastAPI()
    setup_custom_middleware(app)

    @app.get("/widgets/{widget_id}")
    def fail_request(widget_id: str):
        raise RuntimeError(f"session_token={widget_id}")

    with caplog.at_level(logging.INFO, logger="backend.middleware"):
        response = TestClient(app, raise_server_exceptions=False).get(
            "/widgets/path-secret?access_token=query-secret"
        )

    assert response.status_code == 500
    request_records = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "backend.middleware"
    ]
    assert request_records
    completion = next(
        record for record in request_records
        if record["event"] == "http_request_completed"
    )
    assert completion["path"] == "/widgets/{widget_id}"
    assert completion["status_code"] == 500
    assert completion["request_id"] == response.headers["X-Request-ID"]
    assert any(
        record.get("exception_type") == "RuntimeError"
        for record in request_records
    )

    serialized_logs = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name == "backend.middleware"
    )
    assert "path-secret" not in serialized_logs
    assert "query-secret" not in serialized_logs
    assert "session_token=" not in serialized_logs
