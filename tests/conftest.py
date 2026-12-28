import pytest


@pytest.fixture(autouse=True)
def json_snapshot(monkeypatch):
    """Existing tests read data/airports.json even when .env sets DATABASE_URL."""
    monkeypatch.setenv("DATABASE_URL", "")


@pytest.fixture(autouse=True)
def no_sentinel(monkeypatch):
    """Tests never send events to a real Sentinel workspace, even when .env has its keys."""
    monkeypatch.setenv("SENTINEL_INGEST_ENDPOINT", "")
