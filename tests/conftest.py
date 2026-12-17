import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ai_gateway.ledger import Ledger, migrate


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def ledger(tmp_path):
    url = os.getenv("TEST_LEDGER_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    db = create_async_engine(url)
    try:
        await migrate(db)
        await migrate(db)
        yield Ledger(db)
    finally:
        await db.dispose()
