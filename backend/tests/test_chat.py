"""The streamed question -> answer turn, with the LLM replaced by a stub."""

from __future__ import annotations

from collections.abc import Iterator

import groq
import httpx
import pytest
from fastapi.testclient import TestClient

from app.services import llm
from tests.conftest import Api, parse_sse

PAGES = ["Intro page.", "Smart batching sorts sentences by length to reduce padding."]


@pytest.fixture
def setup(api: Api, client: TestClient) -> tuple[dict[str, str], str, str]:
    alice = api.user()
    ws = api.workspace(alice)
    api.upload(alice, ws, PAGES, filename="sbert.pdf")
    conv = client.post(f"/workspaces/{ws}/conversations", json={}, headers=alice).json()["id"]
    return alice, ws, conv


def _ask(client: TestClient, headers: dict, ws: str, conv: str, question: str) -> list[tuple[str, object]]:
    r = client.post(f"/workspaces/{ws}/conversations/{conv}/messages", json={"content": question}, headers=headers)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    return parse_sse(r.text)


def test_answer_streams_with_verified_citations(
    setup: tuple, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice, ws, conv = setup
    seen_sources: list[str] = []

    def fake_stream(question: str, sources: list) -> Iterator[str]:
        seen_sources.extend(s.filename for s in sources)
        yield from ["It sorts sentences ", "by length ", "[sbert.pdf, p. 2]. ", "Also [sbert.pdf, p. 9]."]

    monkeypatch.setattr(llm, "stream_answer", fake_stream)
    events = _ask(client, alice, ws, conv, "What is smart batching?")
    names = [e[0] for e in events]
    assert names[:2] == ["query", "sources"] and names[-1] == "done"
    assert names.count("token") == 4
    assert set(seen_sources) == {"sbert.pdf"}

    done = events[-1][1]
    assert isinstance(done, dict)
    assert [(c["filename"], c["page_number"]) for c in done["citations"]] == [("sbert.pdf", 2)]
    assert done["unverified_citations"] == ["sbert.pdf, p. 9"]  # page 9 was never retrieved

    msgs = client.get(f"/workspaces/{ws}/conversations/{conv}/messages", headers=alice).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["citations"][0]["page_number"] == 2
    title = client.get(f"/workspaces/{ws}/conversations", headers=alice).json()[0]["title"]
    assert title == "What is smart batching?"


def test_follow_up_is_rewritten(setup: tuple, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    alice, ws, conv = setup
    monkeypatch.setattr(llm, "stream_answer", lambda q, s: iter(["Answer [sbert.pdf, p. 2]."]))
    _ask(client, alice, ws, conv, "What is smart batching?")

    calls: list[list] = []

    def fake_rewrite(question: str, history: list) -> str:
        calls.append(history)
        return "Why does smart batching reduce padding?"

    monkeypatch.setattr(llm, "rewrite_question", fake_rewrite)
    events = _ask(client, alice, ws, conv, "why does it help?")
    assert events[0] == ("query", {"standalone_question": "Why does smart batching reduce padding?", "rewritten": True})
    assert [role for role, _ in calls[0]] == ["user", "assistant"]


def test_empty_workspace_says_i_dont_know(api: Api, client: TestClient) -> None:
    alice = api.user()
    ws = api.workspace(alice)
    conv = client.post(f"/workspaces/{ws}/conversations", json={}, headers=alice).json()["id"]
    events = _ask(client, alice, ws, conv, "Anything?")
    tokens = "".join(e[1]["text"] for e in events if e[0] == "token")  # type: ignore[index]
    assert tokens == llm.IDK_ANSWER and events[-1][0] == "done"


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (llm.LLMUnavailable("no key"), "not configured"),
        (
            groq.RateLimitError(
                "rate limited",
                response=httpx.Response(429, request=httpx.Request("POST", "https://api.groq.com")),
                body=None,
            ),
            "usage limit",
        ),
        (RuntimeError("boom"), "Something went wrong"),
    ],
)
def test_llm_failures_become_error_events(
    setup: tuple, client: TestClient, monkeypatch: pytest.MonkeyPatch, error: Exception, expected: str
) -> None:
    alice, ws, conv = setup

    def failing(question: str, sources: list) -> Iterator[str]:
        raise error
        yield  # pragma: no cover  (makes this a generator)

    monkeypatch.setattr(llm, "stream_answer", failing)
    events = _ask(client, alice, ws, conv, "What is smart batching?")
    assert events[-1][0] == "error"
    detail = events[-1][1]["detail"]  # type: ignore[index]
    assert expected in detail and "boom" not in detail  # internals never reach the user
    # The question is saved, but no half-finished answer is.
    roles = [m["role"] for m in client.get(f"/workspaces/{ws}/conversations/{conv}/messages", headers=alice).json()]
    assert roles == ["user"]


def test_conversations_are_private_within_a_workspace(setup: tuple, api: Api, client: TestClient) -> None:
    alice, ws, conv = setup
    api.user("bob@example.com")
    client.post(f"/workspaces/{ws}/members", json={"email": "bob@example.com"}, headers=alice)
    bob = {
        "Authorization": "Bearer "
        + client.post("/auth/login", data={"username": "bob@example.com", "password": "password123"}).json()["access_token"]
    }
    # Bob is a member of the workspace, but alice's conversation is still hers alone.
    assert client.get(f"/workspaces/{ws}/conversations", headers=bob).json() == []
    assert client.get(f"/workspaces/{ws}/conversations/{conv}/messages", headers=bob).status_code == 404
    r = client.post(f"/workspaces/{ws}/conversations/{conv}/messages", json={"content": "hi"}, headers=bob)
    assert r.status_code == 404
    assert client.delete(f"/workspaces/{ws}/conversations/{conv}", headers=bob).status_code == 404


def test_question_validation(setup: tuple, client: TestClient) -> None:
    alice, ws, conv = setup
    url = f"/workspaces/{ws}/conversations/{conv}/messages"
    assert client.post(url, json={"content": ""}, headers=alice).status_code == 422
    assert client.post(url, json={"content": "x" * 4001}, headers=alice).status_code == 422
    assert client.post(url, json={"content": "hi", "mode": "magic"}, headers=alice).status_code == 422
