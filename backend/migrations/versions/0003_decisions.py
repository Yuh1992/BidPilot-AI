"""Append-only human feedback on a single check."""

from alembic import op

revision = "0003_decisions"
down_revision = "0002_reviews"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE app.decisions (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      project_id uuid NOT NULL, check_id uuid NOT NULL,
      actor_id text NOT NULL, revision integer NOT NULL CHECK(revision>0),
      action text NOT NULL CHECK(action IN ('confirm','false_positive','request_evidence')),
      comment text NOT NULL CHECK(length(trim(comment)) BETWEEN 1 AND 2000),
      created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      UNIQUE(check_id,revision),
      FOREIGN KEY(project_id,check_id) REFERENCES app.checks(project_id,id)
    )""")
    op.execute("CREATE INDEX review_changes ON app.checks(review_id,change)")


def downgrade():
    op.drop_index("review_changes", schema="app")
    op.drop_table("decisions", schema="app")
