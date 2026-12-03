"""Rate limiting, request ids, health and the eval results endpoint."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from redis import RedisError

from app.core import rate_limit
from app.core.config import get_settings
from tests.conftest import Api


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the limiter's clock mid-window, so slow requests can't straddle a window boundary."""
    monkeypatch.setattr(rate_limit, "_now", lambda: 1_800_000_030.0)


@pytest.mark.usefixtures("frozen_clock")
def test_login_is_rate_limited_per_ip(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth_per_minute", 3)
    codes = [
        client.post("/auth/login", data={"username": "x@example.com", "password": "guess-1234"}).status_code
        for _ in range(4)
    ]
    assert codes == [401, 401, 401, 429]
    r = client.post("/auth/login", data={"username": "x@example.com", "password": "guess-1234"})
    assert r.status_code == 429 and r.headers["Retry-After"] == "31"  # 30 s left in the window, +1


@pytest.mark.usefixtures("frozen_clock")
def test_questions_are_rate_limited_per_user(api: Api, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    alice, bob = api.user(), api.user()
    ws_a, ws_b = api.workspace(alice), api.workspace(bob)
    conv_a = client.post(f"/workspaces/{ws_a}/conversations", json={}, headers=alice).json()["id"]
    conv_b = client.post(f"/workspaces/{ws_b}/conversations", json={}, headers=bob).json()["id"]
    monkeypatch.setattr(get_settings(), "rate_limit_questions_per_minute", 2)

    def ask(h: dict, ws: str, conv: str) -> int:
        return client.post(f"/workspaces/{ws}/conversations/{conv}/messages", json={"content": "hi"}, headers=h).status_code

    assert [ask(alice, ws_a, conv_a) for _ in range(3)] == [200, 200, 429]
    assert ask(bob, ws_b, conv_b) == 200  # bob has his own budget


def test_limiter_fails_open_without_redis(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class Down:
        def pipeline(self) -> None:
            raise RedisError("connection refused")

    monkeypatch.setattr(rate_limit, "_redis", lambda: Down())
    monkeypatch.setattr(get_settings(), "rate_limit_auth_per_minute", 1)
    codes = {client.post("/auth/login", data={"username": "x@example.com", "password": "pw-12345"}).status_code for _ in range(3)}
    assert codes == {401}  # never 429, never 500


def test_request_id_header(client: TestClient) -> None:
    generated = client.get("/health").headers["X-Request-ID"]
    assert len(generated) == 32
    assert client.get("/health", headers={"X-Request-ID": "trace-abc.1"}).headers["X-Request-ID"] == "trace-abc.1"
    # Unsafe ids (log injection) are replaced, not echoed.
    assert client.get("/health", headers={"X-Request-ID": "bad id\nINFO fake"}).headers["X-Request-ID"] != "bad id\nINFO fake"


def test_unhandled_errors_are_hidden(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import workspaces as ws_service

    def explode(*_: object) -> None:
        raise RuntimeError("database password is hunter2")

    monkeypatch.setattr(ws_service, "list_workspaces", explode)
    headers = {"Authorization": "Bearer " + _token(client)}
    r = TestClient(client.app, raise_server_exceptions=False).get("/workspaces", headers=headers)
    assert r.status_code == 500
    assert "hunter2" not in r.text
    assert r.json()["request_id"] == r.headers["X-Request-ID"]


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "database": "ok", "redis": "ok"}


def test_eval_runs_endpoint(client: TestClient) -> None:
    from app.db.session import SessionLocal
    from app.models import EvalRun

    with SessionLocal() as db:
        # Separate commits: created_at is the transaction time, so runs need their own.
        for run in [
            EvalRun(name="hybrid_rerank", config={"v": 1}, metrics={"hit@5": 0.5}),
            EvalRun(name="hybrid_rerank", config={"v": 2}, metrics={"hit@5": 0.9}),
            EvalRun(name="baseline", config={}, metrics={"hit@5": 0.6}),
        ]:
            db.add(run)
            db.commit()
    assert client.get("/eval/runs").status_code == 401
    runs = client.get("/eval/runs", headers={"Authorization": "Bearer " + _token(client)}).json()
    latest = {r["name"]: r["metrics"]["hit@5"] for r in runs}
    assert latest == {"baseline": 0.6, "hybrid_rerank": 0.9}  # only the newest run per config


def _token(client: TestClient) -> str:
    client.post("/auth/register", json={"email": "t@example.com", "password": "password123"})
    return client.post("/auth/login", data={"username": "t@example.com", "password": "password123"}).json()["access_token"]
