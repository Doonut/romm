from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from main import app

from handler.redis_handler import sync_cache


@pytest.fixture
def client() -> Iterator[TestClient]:
    # The audit log remembers recent downloads here, to record a repeated one once.
    sync_cache.flushall()
    with TestClient(app) as client:
        yield client
    sync_cache.flushall()
