"""Immutable review inputs, requirements, results and original evidence."""

from alembic import op

revision = "0002_reviews"
down_revision = "0001_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE app.reviews (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      project_id uuid NOT NULL REFERENCES app.projects(id),
      mode text NOT NULL DEFAULT 'initial',
      status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','completed','partial','failed')),
      stage text NOT NULL DEFAULT 'prepare',
      baseline_id uuid, requirements_source_id uuid, retry_of_id uuid,
      categories text[] NOT NULL, accept_partial boolean NOT NULL,
      request_key text NOT NULL, request_hash char(64) NOT NULL,
      config jsonb NOT NULL, gaps jsonb NOT NULL, error_code text,
      created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz,
      heartbeat_at timestamptz, finished_at timestamptz,
      UNIQUE(project_id,id), UNIQUE(project_id,request_key),
      FOREIGN KEY(project_id,retry_of_id) REFERENCES app.reviews(project_id,id),
      FOREIGN KEY(project_id,baseline_id) REFERENCES app.reviews(project_id,id),
      FOREIGN KEY(project_id,requirements_source_id) REFERENCES app.reviews(project_id,id)
    )""")
    op.execute("CREATE INDEX review_recent ON app.reviews(project_id,created_at DESC)")
    op.execute("CREATE INDEX review_work ON app.reviews(status, heartbeat_at)")
    op.execute("""
    CREATE TABLE app.review_inputs (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      project_id uuid NOT NULL, review_id uuid NOT NULL, document_id uuid NOT NULL,
      version_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(review_id,document_id), UNIQUE(project_id,review_id,version_id),
      FOREIGN KEY(project_id,review_id) REFERENCES app.reviews(project_id,id),
      FOREIGN KEY(project_id,document_id,version_id)
        REFERENCES app.document_versions(project_id,document_id,id)
    )""")
    op.execute("""
    CREATE TABLE app.requirements (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL,
      review_id uuid NOT NULL, requirement_key text NOT NULL, source_block_id uuid NOT NULL,
      quote_start int NOT NULL, quote_end int NOT NULL, subject text NOT NULL,
      condition text NOT NULL, operator text, threshold numeric, unit text,
      mandatory boolean NOT NULL, consequence text, created_at timestamptz NOT NULL DEFAULT now(),
      CHECK(quote_start >= 0 AND quote_end > quote_start),
      UNIQUE(review_id,requirement_key), UNIQUE(project_id,id),
      FOREIGN KEY(project_id,review_id) REFERENCES app.reviews(project_id,id),
      FOREIGN KEY(project_id,source_block_id) REFERENCES app.blocks(project_id,id)
    )""")
    op.execute("""
    CREATE TABLE app.checks (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL,
      review_id uuid NOT NULL, requirement_id uuid, check_key text NOT NULL,
      category text NOT NULL, outcome text NOT NULL DEFAULT 'incomplete'
        CHECK(outcome IN ('pass','deviation','needs_review','incomplete','no_evidence')),
      severity text, reason text NOT NULL DEFAULT '等待执行', suggestion text,
      retrieval_scope jsonb NOT NULL, previous_check_id uuid, change text,
      created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(project_id,id),
      UNIQUE(review_id,check_key), UNIQUE(review_id,previous_check_id),
      FOREIGN KEY(project_id,review_id) REFERENCES app.reviews(project_id,id),
      FOREIGN KEY(project_id,requirement_id) REFERENCES app.requirements(project_id,id),
      FOREIGN KEY(project_id,previous_check_id) REFERENCES app.checks(project_id,id)
    )""")
    op.execute("CREATE INDEX review_filter ON app.checks(review_id,outcome,category)")
    op.execute("""
    CREATE TABLE app.evidence (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL,
      check_id uuid NOT NULL, block_id uuid NOT NULL,
      side text NOT NULL CHECK(side IN ('bid','tender')),
      start_offset int NOT NULL, end_offset int NOT NULL, quote text NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      CHECK(start_offset>=0 AND end_offset>start_offset AND length(quote)=end_offset-start_offset),
      UNIQUE(check_id,block_id,start_offset,end_offset),
      FOREIGN KEY(project_id,check_id) REFERENCES app.checks(project_id,id),
      FOREIGN KEY(project_id,block_id) REFERENCES app.blocks(project_id,id)
    )""")


def downgrade():
    for table in ("evidence", "checks", "requirements", "review_inputs", "reviews"):
        op.drop_table(table, schema="app")
