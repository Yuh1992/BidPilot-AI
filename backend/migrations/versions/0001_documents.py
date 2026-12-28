"""M01 project, document history and source blocks."""

from alembic import op

revision = "0001_documents"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE app.projects (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        owner_id text NOT NULL,
        name varchar(120) NOT NULL CHECK (length(trim(name))>0),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX projects_recent ON app.projects(owner_id,updated_at DESC)")
    op.execute("""
    CREATE TABLE app.documents (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        project_id uuid NOT NULL REFERENCES app.projects(id),
        kind text NOT NULL CHECK (kind IN ('tender','commercial','technical','attachment')),
        label varchar(100) NOT NULL CHECK (length(trim(label))>0),
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (project_id,id), UNIQUE (project_id,kind,label)
    )""")
    op.execute("""
    CREATE TABLE app.document_versions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        project_id uuid NOT NULL,
        document_id uuid NOT NULL,
        version_no int NOT NULL CHECK (version_no>0),
        original_name text NOT NULL,
        storage_key text UNIQUE NOT NULL,
        sha256 char(64) NOT NULL,
        byte_size bigint NOT NULL CHECK (byte_size>0),
        media_type text NOT NULL,
        parse_status text NOT NULL DEFAULT 'parsing'
          CHECK (parse_status IN ('parsing','ready','partial','failed')),
        parser_version text NOT NULL,
        gaps jsonb NOT NULL DEFAULT '[]',
        created_at timestamptz NOT NULL DEFAULT now(),
        parsed_at timestamptz,
        UNIQUE (project_id,id), UNIQUE (document_id,version_no),
        UNIQUE (project_id,document_id,id),
        FOREIGN KEY (project_id,document_id) REFERENCES app.documents(project_id,id)
    )""")
    op.execute("""
    CREATE TABLE app.blocks (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        project_id uuid NOT NULL,
        version_id uuid NOT NULL,
        ordinal int NOT NULL CHECK (ordinal>0),
        content text NOT NULL,
        locator jsonb NOT NULL,
        embedding vector(512),
        embedding_model text,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (project_id,id), UNIQUE (version_id,ordinal),
        CHECK ((embedding IS NULL) = (embedding_model IS NULL)),
        FOREIGN KEY (project_id,version_id) REFERENCES app.document_versions(project_id,id)
    )""")


def downgrade():
    for table in ("blocks", "document_versions", "documents", "projects"):
        op.drop_table(table, schema="app")
