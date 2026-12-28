"""Run explicitly on an empty BidPilot schema. Roll back all DDL."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import engine


@pytest.mark.skipif(os.getenv("BIDPILOT_EMPTY_SCHEMA") != "1", reason="empty DB only")
def test_migration_cycle():
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    with engine().connect() as conn:
        config.attributes["connection"] = conn
        count = text("select count(*) from pg_tables where schemaname='app'")
        assert conn.scalar(count) == 0
        for target in ["head", "base", "head"]:
            if target == "base":
                command.downgrade(config, target)
                assert conn.scalar(count) == 1
            else:
                command.upgrade(config, target)
                assert conn.scalar(count) == 11
        conn.rollback()
        assert conn.scalar(count) == 0
