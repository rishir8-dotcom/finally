"""Pytest configuration. asyncio_mode = "auto" is set in pyproject.toml."""

from __future__ import annotations

import pytest


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    """Hermetic env for app tests: temp DB, simulator, mock LLM, no static dir."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("LLM_MOCK", "true")
    monkeypatch.setenv("STATIC_DIR", str(tmp_path / "no-static"))
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    return tmp_path


@pytest.fixture
def make_client(app_env):
    """Factory: make_client(llm=None) -> started TestClient on a fresh app."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    clients = []

    def _make(llm=None):
        app = create_app()
        if llm is not None:
            app.state.llm = llm
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()
