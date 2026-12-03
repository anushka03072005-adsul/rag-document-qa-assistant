from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.services.retrieval import RetrievedChunk, rrf_merge
from tests.conftest import Api


def _chunk(cid: int, **ranks: int) -> RetrievedChunk:
    return RetrievedChunk(cid, uuid.uuid4(), "f.pdf", 1, cid, f"chunk {cid}", 0.0, **ranks)


def test_rrf_rewards_agreement() -> None:
    vector = [_chunk(1, vector_rank=1), _chunk(2, vector_rank=2), _chunk(3, vector_rank=3)]
    keyword = [_chunk(3, keyword_rank=1), _chunk(4, keyword_rank=2)]
    merged = rrf_merge([vector, keyword], k=60)
    ids = [c.chunk_id for c in merged]
    # 3 is in both lists, so it beats 1 (top of only one list).
    assert ids[0] == 3
    assert set(ids) == {1, 2, 3, 4}
    top = merged[0]
    assert (top.vector_rank, top.keyword_rank) == (3, 1)
    assert top.score == pytest.approx(1 / 63 + 1 / 61)


def test_rrf_ties_are_deterministic() -> None:
    a = rrf_merge([[_chunk(5)], [_chunk(2)]])
    b = rrf_merge([[_chunk(2)], [_chunk(5)]])
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b] == [2, 5]


@pytest.mark.parametrize("mode", ["vector", "hybrid", "hybrid_rerank"])
def test_retrieval_never_leaves_the_workspace(api: Api, client: TestClient, mode: str) -> None:
    alice, bob = api.user(), api.user()
    ws_a, ws_b = api.workspace(alice, "A"), api.workspace(bob, "B")
    # Bob's document matches the query far better than anything in Alice's workspace.
    api.upload(alice, ws_a, ["Gardening tips: water tomatoes in the morning."], filename="garden.pdf")
    api.upload(bob, ws_b, ["The quarterly revenue forecast for the falcon project is 4 million."], filename="secret.pdf")

    r = client.post(
        f"/workspaces/{ws_a}/retrieve",
        json={"query": "falcon project quarterly revenue forecast", "mode": mode},
        headers=alice,
    )
    assert r.status_code == 200
    assert {c["filename"] for c in r.json()} <= {"garden.pdf"}


def test_finds_the_right_page(api: Api, client: TestClient) -> None:
    alice = api.user()
    ws = api.workspace(alice)
    api.upload(
        alice,
        ws,
        [
            "Introduction to the handbook and its purpose.",
            "Refund policy: customers may return items within 30 days for a full refund.",
            "Shipping takes five business days within the country.",
        ],
        filename="handbook.pdf",
    )
    for mode in ("vector", "hybrid", "hybrid_rerank"):
        hits = client.post(
            f"/workspaces/{ws}/retrieve", json={"query": "how many days to return items for a refund", "mode": mode}, headers=alice
        ).json()
        assert hits[0]["page_number"] == 2, (mode, hits)


def test_keyword_search_matches_any_word(api: Api, client: TestClient) -> None:
    """Words are OR-ed: a chunk containing only some query words still matches."""
    alice = api.user()
    ws = api.workspace(alice)
    api.upload(alice, ws, ["Photosynthesis converts light into chemical energy."])
    from app.db.session import SessionLocal
    from app.services.retrieval import keyword_search

    with SessionLocal() as db:
        hits = keyword_search(db, uuid.UUID(ws), "what is photosynthesis in zebras", 5)
    assert len(hits) == 1 and hits[0].keyword_rank == 1


def test_empty_workspace_returns_nothing(api: Api, client: TestClient) -> None:
    alice = api.user()
    ws = api.workspace(alice)
    r = client.post(f"/workspaces/{ws}/retrieve", json={"query": "anything"}, headers=alice)
    assert r.status_code == 200 and r.json() == []
