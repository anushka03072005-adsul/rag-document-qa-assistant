from __future__ import annotations

import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgresql://u:p@db.example.com/app?sslmode=require", "postgresql+psycopg://u:p@db.example.com/app?sslmode=require"),
        ("postgres://u:p@db.example.com/app", "postgresql+psycopg://u:p@db.example.com/app"),
        ("postgresql+psycopg://u:p@localhost/app", "postgresql+psycopg://u:p@localhost/app"),
    ],
)
def test_hosted_database_urls_get_the_driver(given: str, expected: str) -> None:
    """Neon and similar hosts give plain postgres URLs; they must work as-is."""
    assert Settings(database_url=given).database_url == expected  # type: ignore[call-arg]
