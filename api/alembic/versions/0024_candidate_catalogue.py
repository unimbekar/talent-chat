"""Admin candidate catalogue with custom columns."""

from alembic import op

revision = "0024_candidate_catalogue"
down_revision = "0023_document_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS catalogue_columns (
            id UUID PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'text',
            default_value TEXT NOT NULL DEFAULT '',
            builtin BOOLEAN NOT NULL DEFAULT false,
            position INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS catalogue_rows (
            id UUID PRIMARY KEY,
            candidate_id UUID UNIQUE REFERENCES candidates(id) ON DELETE SET NULL,
            values JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS catalogue_skips (
            candidate_id UUID PRIMARY KEY REFERENCES candidates(id) ON DELETE CASCADE
        )
        """
    )
    op.execute("GRANT ALL ON catalogue_columns, catalogue_rows, catalogue_skips TO app_admin")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS catalogue_rows")
    op.execute("DROP TABLE IF EXISTS catalogue_skips")
    op.execute("DROP TABLE IF EXISTS catalogue_columns")
