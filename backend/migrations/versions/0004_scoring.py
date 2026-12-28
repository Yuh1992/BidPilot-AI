"""Optional scoring evidence summary, frozen per check."""

from alembic import op

revision = "0004_scoring"
down_revision = "0003_decisions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE app.checks ADD COLUMN scoring jsonb")


def downgrade():
    op.drop_column("checks", "scoring", schema="app")
