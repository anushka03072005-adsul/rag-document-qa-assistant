from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import Api


def _post(client: TestClient, headers: dict, ws: str, name: str, data: bytes):  # type: ignore[no-untyped-def]
    return client.post(f"/workspaces/{ws}/documents", files={"file": (name, data, "application/pdf")}, headers=headers)


def test_upload_is_processed_into_chunks(api: Api, client: TestClient) -> None:
    alice = api.user()
    ws = api.workspace(alice)
    doc = api.upload(alice, ws, ["Page one about apples.", "Page two about oranges."], filename="../../fruit.pdf")

    assert doc["status"] == "ready", doc
    assert doc["page_count"] == 2 and doc["chunk_count"] == 2
    assert doc["filename"] == "fruit.pdf"  # path parts from the client are dropped
    # Stored under a server-chosen name inside the workspace's folder.
    stored = list(Path(get_settings().upload_dir, ws).glob("*.pdf"))
    assert [p.stem for p in stored] == [doc["id"]]


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [
        ("notes.txt", b"%PDF-1.7 hello", 415),  # wrong extension
        ("fake.pdf", b"MZ\x90\x00 not a pdf", 415),  # wrong file signature
        ("empty.pdf", b"", 400),
    ],
)
def test_upload_rejections(api: Api, client: TestClient, name: str, data: bytes, status: int) -> None:
    alice = api.user()
    ws = api.workspace(alice)
    assert _post(client, alice, ws, name, data).status_code == status
    assert client.get(f"/workspaces/{ws}/documents", headers=alice).json() == []


def test_upload_size_limit(api: Api, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    alice = api.user()
    ws = api.workspace(alice)
    r = _post(client, alice, ws, "big.pdf", b"%PDF-" + b"0" * (1024 * 1024 + 10))
    assert r.status_code == 413
    assert not list(Path(get_settings().upload_dir, ws).glob("*")), "partial file left on disk"


def test_pdf_without_text_fails_with_reason(api: Api) -> None:
    alice = api.user()
    ws = api.workspace(alice)
    doc = api.upload(alice, ws, [""])  # a blank page, like an un-OCRed scan
    assert doc["status"] == "failed"
    assert "No extractable text" in doc["error"]


def test_delete_permissions(api: Api, client: TestClient) -> None:
    alice, bob, carol = api.user("alice@example.com"), api.user("bob@example.com"), api.user("carol@example.com")
    ws = api.workspace(alice)
    for email in ("bob@example.com", "carol@example.com"):
        client.post(f"/workspaces/{ws}/members", json={"email": email}, headers=alice)

    bobs = api.upload(bob, ws, ["bob's notes"])
    # Another member may not delete it; the uploader and the owner may.
    assert client.delete(f"/workspaces/{ws}/documents/{bobs['id']}", headers=carol).status_code == 403
    assert client.delete(f"/workspaces/{ws}/documents/{bobs['id']}", headers=bob).status_code == 204

    another = api.upload(bob, ws, ["more notes"])
    assert client.delete(f"/workspaces/{ws}/documents/{another['id']}", headers=alice).status_code == 204
    assert client.get(f"/workspaces/{ws}/documents", headers=alice).json() == []
    assert not list(Path(get_settings().upload_dir, ws).glob("*.pdf"))


def test_document_ids_do_not_cross_workspaces(api: Api, client: TestClient) -> None:
    alice = api.user()
    ws_a, ws_b = api.workspace(alice, "A"), api.workspace(alice, "B")
    doc = api.upload(alice, ws_a, ["in A"])
    # Same user, but asking through the wrong workspace: not found.
    assert client.get(f"/workspaces/{ws_b}/documents/{doc['id']}", headers=alice).status_code == 404
    assert client.delete(f"/workspaces/{ws_b}/documents/{doc['id']}", headers=alice).status_code == 404
