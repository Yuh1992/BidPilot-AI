import os
from contextlib import contextmanager

import pytest

from app import db


@pytest.fixture
def database(monkeypatch, tmp_path):
    if os.getenv("BIDPILOT_DB_TEST") != "1":
        pytest.skip("requires migrated local BidPilot database")
    with db.engine().connect() as conn:
        tx = conn.begin()

        class TestEngine:
            @contextmanager
            def connect(self):
                with conn.begin_nested():
                    yield conn

            begin = connect

        monkeypatch.setattr(db, "engine", TestEngine)
        monkeypatch.setattr(db, "STORAGE", tmp_path)
        monkeypatch.setattr(db, "OWNER", "integration-test")
        try:
            yield conn
        finally:
            tx.rollback()
