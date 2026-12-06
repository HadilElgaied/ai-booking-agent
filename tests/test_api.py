"""Tests HTTP : nécessitent fastapi + httpx (pip install -r requirements-dev.txt)."""
import hashlib
import hmac
import json
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Config  # noqa: E402
from app.main import create_app, build_service  # noqa: E402


@pytest.fixture
def client():
    cfg = Config(db_path=":memory:", app_secret="s", verify_token="tok", admin_token="adm", enable_simulate=True)
    return TestClient(create_app(cfg, build_service(cfg)))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "llm": "mock"}


def test_handshake(client):
    ok = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "tok", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "42"}).status_code == 403


def test_signed_webhook(client):
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": "+21655123456", "id": "w1", "type": "text", "text": {"body": "bonjour"}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert client.post("/webhook", content=body, headers={"X-Hub-Signature-256": sig}).json() == {"processed": 1}
    assert client.post("/webhook", content=body, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 401


def test_simulate_validation_and_admin(client):
    assert client.post("/simulate", json={"phone": "abc", "text": "x"}).status_code == 422
    assert client.post("/simulate", json={"phone": "+21655123456", "text": "bonjour"}).status_code == 200
    assert client.get("/admin/appointments").status_code == 401
    assert client.get("/admin/appointments", headers={"X-Admin-Token": "adm"}).json() == []
