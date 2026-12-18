from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from app.main import create_app


@pytest.fixture
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    """Provide an isolated ASGI test client backed by a temporary SQLite database."""
    monkeypatch.setenv("PUBSUB_DISABLE_DEFAULT_ADMIN", "1")
    db_path = tmp_path / "test_pubsub.db"
    app = create_app(db_path=str(db_path), start_background_worker=False)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client
