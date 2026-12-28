from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url

ROOT = Path(__file__).resolve().parents[2]
STORAGE = ROOT / ".local" / "uploads"
OWNER = "local"


@lru_cache
def engine() -> Engine:
    url = make_url(dotenv_values(ROOT / ".env")["DATABASE_URL"])
    if (url.host, url.port, url.username, url.database) != (
        "127.0.0.1",
        15432,
        "bidpilot_app",
        "bidpilot",
    ):
        raise RuntimeError("Unexpected BidPilot database")
    return create_engine(
        url, pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 5}
    )
