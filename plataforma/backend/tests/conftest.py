from __future__ import annotations

import os

import pytest_asyncio

from app.db import criar_pool

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://tele:tele@localhost:5432/telemetria"
)


@pytest_asyncio.fixture
async def pool():
    p = await criar_pool(TEST_DATABASE_URL)
    yield p
    await p.close()
