"""Workspace access control: the rule every other feature relies on."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests.conftest import Api


def test_create_and_list(api: Api, client: TestClient) -> None:
    alice = api.user()
    ws = api.workspace(alice, "Research")
    listed = client.get("/workspaces", headers=alice).json()
    assert [(w["id"], w["name"], w["role"]) for w in listed] == [(ws, "Research", "owner")]


def test_outsider_gets_404_everywhere(api: Api, client: TestClient) -> None:
    alice, mallory = api.user(), api.user()
    ws = api.workspace(alice)
    api.upload(alice, ws, ["secret text about project falcon"])

    assert client.get("/workspaces", headers=mallory).json() == []
    # 404 (not 403) so an outsider can't even confirm the workspace exists.
    for method, path, kw in [
        ("GET", f"/workspaces/{ws}", {}),
        ("GET", f"/workspaces/{ws}/members", {}),
        ("GET", f"/workspaces/{ws}/documents", {}),
        ("GET", f"/workspaces/{ws}/conversations", {}),
        ("POST", f"/workspaces/{ws}/conversations", {"json": {}}),
        ("POST", f"/workspaces/{ws}/retrieve", {"json": {"query": "project falcon"}}),
        ("POST", f"/workspaces/{ws}/members", {"json": {"email": "x@example.com"}}),
    ]:
        r = client.request(method, path, headers=mallory, **kw)
        assert r.status_code == 404, (method, path, r.status_code)

    # A workspace that really does not exist looks the same.
    assert client.get(f"/workspaces/{uuid.uuid4()}", headers=mallory).status_code == 404


def test_invite_member(api: Api, client: TestClient) -> None:
    alice = api.user("alice@example.com")
    bob = api.user("bob@example.com")
    ws = api.workspace(alice)

    assert client.post(f"/workspaces/{ws}/members", json={"email": "bob@example.com"}, headers=alice).status_code == 201
    assert client.post(f"/workspaces/{ws}/members", json={"email": "bob@example.com"}, headers=alice).status_code == 409
    assert client.post(f"/workspaces/{ws}/members", json={"email": "no@example.com"}, headers=alice).status_code == 404

    assert client.get(f"/workspaces/{ws}", headers=bob).json()["role"] == "member"
    # Members can't invite; only the owner can.
    api.user("carol@example.com")
    r = client.post(f"/workspaces/{ws}/members", json={"email": "carol@example.com"}, headers=bob)
    assert r.status_code == 403
