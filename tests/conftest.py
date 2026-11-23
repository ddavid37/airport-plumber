import pytest


@pytest.fixture(autouse=True)
def json_snapshot(monkeypatch):
    """Existing tests read data/airports.json even when .env sets DATABASE_URL."""
    monkeypatch.setenv("DATABASE_URL", "")
