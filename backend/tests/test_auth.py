from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.security import create_token


def test_register_login_me(client: TestClient) -> None:
    r = client.post("/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 201
    assert "password" not in r.text and "hash" not in r.text

    r = client.post("/auth/login", data={"username": "a@example.com", "password": "password123"})
    assert r.status_code == 200
    tokens = r.json()
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "a@example.com"


def test_duplicate_email_rejected(client: TestClient) -> None:
    body = {"email": "dup@example.com", "password": "password123"}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/register", json=body).status_code == 409


def test_register_validation(client: TestClient) -> None:
    assert client.post("/auth/register", json={"email": "x@example.com", "password": "short"}).status_code == 422
    assert client.post("/auth/register", json={"email": "not-an-email", "password": "password123"}).status_code == 422
    too_long = "é" * 40  # 80 bytes: over bcrypt's 72-byte limit
    assert client.post("/auth/register", json={"email": "y@example.com", "password": too_long}).status_code == 422


def test_wrong_password_and_unknown_user(client: TestClient) -> None:
    client.post("/auth/register", json={"email": "b@example.com", "password": "password123"})
    bad = client.post("/auth/login", data={"username": "b@example.com", "password": "wrong-password"})
    unknown = client.post("/auth/login", data={"username": "nobody@example.com", "password": "password123"})
    # Same answer for both, so login can't be used to discover which emails exist.
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()


def test_refresh_flow(client: TestClient) -> None:
    client.post("/auth/register", json={"email": "c@example.com", "password": "password123"})
    tokens = client.post("/auth/login", data={"username": "c@example.com", "password": "password123"}).json()

    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200 and r.json()["access_token"]

    # Token types are not interchangeable.
    assert client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]}).status_code == 401
    as_access = {"Authorization": f"Bearer {tokens['refresh_token']}"}
    assert client.get("/auth/me", headers=as_access).status_code == 401


def test_bad_tokens(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    # Well-formed token for a user that does not exist.
    import uuid

    ghost = create_token(uuid.uuid4(), "access")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {ghost}"}).status_code == 401
