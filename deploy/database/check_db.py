"""Run from the project virtual environment. No business data is used."""
from pathlib import Path

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, select, text


def main():
    env = Path(__file__).resolve().parents[2] / ".env"
    url = next(line.split("=", 1)[1] for line in env.read_text(encoding="utf-8-sig").splitlines()
               if line.startswith("DATABASE_URL="))
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    probe = Table(
        "bidpilot_db_probe", MetaData(),
        Column("id", Integer, primary_key=True, autoincrement=False),
        Column("embedding", VECTOR(512), nullable=False),
        prefixes=["TEMPORARY"],
    )
    with engine.connect() as conn:
        identity = conn.execute(text("""
            SELECT current_database(), current_user, current_schema(),
                   rolsuper, rolcreatedb, rolcreaterole
            FROM pg_roles WHERE rolname = current_user
        """)).one()
        if tuple(identity) != ("bidpilot", "bidpilot_app", "app", False, False, False):
            raise RuntimeError(f"Unexpected database or role: {identity}")
        versions = conn.execute(text("""
            SELECT current_setting('server_version'), extversion
            FROM pg_extension WHERE extname = 'vector'
        """)).one()
        print("PostgreSQL / pgvector:", *versions)
        print("Database / user / schema:", *identity[:3])
        probe.create(conn)
        first = [1.0, 0.0] + [0.0] * 510
        second = [0.0, 1.0] + [0.0] * 510
        conn.execute(probe.insert(), [{"id": 1, "embedding": first},
                                      {"id": 2, "embedding": second}])
        distance = probe.c.embedding.cosine_distance(second)
        results = conn.execute(select(probe.c.id, distance).order_by(distance)).all()
        if results != [(2, 0.0), (1, 1.0)]:
            raise RuntimeError(f"Unexpected cosine distances: {results}")
        conn.rollback()
        if conn.scalar(text("SELECT to_regclass('pg_temp.bidpilot_db_probe')")) is not None:
            raise RuntimeError("Probe table still exists")
        print("PASS: 512-dimensional vector insert, cosine ranking and rollback")


if __name__ == "__main__":
    main()
