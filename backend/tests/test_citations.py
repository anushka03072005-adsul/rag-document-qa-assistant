"""Citation checking: the UI only links citations that point at a retrieved source."""

from __future__ import annotations

import uuid

from app.services.llm import extract_citations
from app.services.retrieval import RetrievedChunk

DOC = uuid.uuid4()
SOURCES = [
    RetrievedChunk(1, DOC, "Report.pdf", 4, 0, "Revenue grew 12% in 2024.", 0.9),
    RetrievedChunk(2, DOC, "Report.pdf", 7, 1, "Costs fell.", 0.8),
    RetrievedChunk(3, DOC, "Report.pdf", 4, 2, "A second chunk on page 4.", 0.7),
]


def test_verified_and_unverified() -> None:
    answer = "Revenue grew [Report.pdf, p. 4]. Costs fell [Report.pdf, p. 7]. Profit doubled [Report.pdf, p. 99]."
    verified, unverified = extract_citations(answer, SOURCES)
    assert [(c.page_number, c.chunk_id) for c in verified] == [(4, 1), (7, 2)]
    assert unverified == ["Report.pdf, p. 99"]
    assert verified[0].snippet.startswith("Revenue grew")


def test_repeats_counted_once_and_best_chunk_wins() -> None:
    answer = "A [Report.pdf, p. 4]. B [Report.pdf, p. 4]."
    verified, _ = extract_citations(answer, SOURCES)
    assert [c.chunk_id for c in verified] == [1]  # chunk 1 outranks chunk 3 on the same page


def test_label_variants() -> None:
    for label in ["[report.pdf, p. 7]", "[Report.pdf, page 7]", "[Report.pdf,p.7]", "【Report.pdf, p. 7】", "[Report.pdf, p. 7]"]:
        verified, unverified = extract_citations(f"Costs fell {label}.", SOURCES)
        assert [c.page_number for c in verified] == [7], label
        assert unverified == []


def test_several_labels_in_one_bracket() -> None:
    verified, _ = extract_citations("Both [Report.pdf, p. 4; Report.pdf, p. 7].", SOURCES)
    assert [c.page_number for c in verified] == [4, 7]


def test_non_citation_brackets_ignored() -> None:
    verified, unverified = extract_citations("Use the [Enter] key and see [1].", SOURCES)
    assert verified == [] and unverified == []
