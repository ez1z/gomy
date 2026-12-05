import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import app  # noqa: E402


@pytest.fixture(autouse=True)
def _temp_store(tmp_path, monkeypatch):
    """Every test gets its own database and uploads dir."""
    import store

    monkeypatch.setenv("GOMY_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("GOMY_UPLOADS", str(tmp_path / "uploads"))
    store.init()
    yield
    store.close()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Any accidental real HTTP call fails loudly."""
    import urllib.request

    def _blocked(*args, **kwargs):
        raise AssertionError("network access attempted in a test")

    monkeypatch.setattr(urllib.request, "urlopen", _blocked)
