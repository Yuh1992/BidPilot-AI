import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import engine


@pytest.mark.skipif(os.getenv("BIDPILOT_M01_SCHEMA") != "1", reason="pre-M02 only")
def test_review_migration_cycle():
    cycle("0001_documents", "0002_reviews")


@pytest.mark.skipif(os.getenv("BIDPILOT_M02_SCHEMA") != "1", reason="pre-M03 only")
def test_decision_migration_cycle():
    cycle("0002_reviews", "0003_decisions")


@pytest.mark.skipif(os.getenv("BIDPILOT_M03_SCHEMA") != "1", reason="pre-M04 only")
def test_scoring_migration_cycle():
    cycle("0003_decisions", "0004_scoring")


def cycle(before, after):
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    with engine().connect() as conn:
        cfg.attributes["connection"] = conn
        version = text("SELECT version_num FROM app.alembic_version")
        assert conn.scalar(version) == before
        command.upgrade(cfg, after)
        assert conn.scalar(version) == after
        command.downgrade(cfg, before)
        assert conn.scalar(version) == before
        command.upgrade(cfg, after)
        assert conn.scalar(version) == after
        conn.rollback()
        assert conn.scalar(version) == before
