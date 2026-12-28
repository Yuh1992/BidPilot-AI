from alembic import context
from sqlalchemy import text

from app.db import engine


def migrate(connection):
    if connection.execute(text("select current_schema()")).scalar_one() != "app":
        raise RuntimeError("Expected app schema")
    context.configure(connection=connection, version_table_schema="app")
    with context.begin_transaction():
        context.run_migrations()


external = context.config.attributes.get("connection")
if external is None:
    with engine().begin() as conn:
        migrate(conn)
else:
    migrate(external)
