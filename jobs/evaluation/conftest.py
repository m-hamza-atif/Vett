import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from services.gateway_data.src.store import Store


@pytest.fixture
def phase2_store():
    dsn = os.getenv("VETT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("Set VETT_TEST_POSTGRES_DSN to run PostgreSQL integration tests")
    schema = "test_phase2_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        store = Store(make_conninfo(dsn, options=f"-c search_path={schema}"))
        store.migrate()
        yield store
    finally:
        with psycopg.connect(dsn, autocommit=True) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def phase2_redis():
    url = os.getenv("VETT_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set VETT_TEST_REDIS_URL to run Redis integration tests")
    return url
