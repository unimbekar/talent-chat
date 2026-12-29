"""Folders and files the desk can keep and attach."""

from alembic import op

revision = "0023_document_library"
down_revision = "0022_proposal_deadline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS library_folders (
            id UUID PRIMARY KEY,
            parent_id UUID REFERENCES library_folders(id) ON DELETE RESTRICT,
            name TEXT NOT NULL,
            created_by TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS library_folders_parent_name
        ON library_folders (COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'), lower(name))
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS library_documents (
            id UUID PRIMARY KEY,
            folder_id UUID REFERENCES library_folders(id) ON DELETE RESTRICT,
            title TEXT NOT NULL,
            filename TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            stored_name TEXT NOT NULL,
            uploaded_by TEXT NOT NULL DEFAULT '',
            example_key TEXT UNIQUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS library_seeds (
            key TEXT PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("GRANT ALL ON library_folders, library_documents, library_seeds TO app_admin")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS library_documents")
    op.execute("DROP TABLE IF EXISTS library_folders")
    op.execute("DROP TABLE IF EXISTS library_seeds")
