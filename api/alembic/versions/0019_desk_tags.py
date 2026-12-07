"""Private admin tags on jobs and candidates."""

from alembic import op

revision = "0019_desk_tags"
down_revision = "0018_job_archive"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS desk_tags (
            id UUID PRIMARY KEY,
            name TEXT NOT NULL,
            name_key TEXT NOT NULL UNIQUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS job_tags (
            job_id UUID NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            tag_id UUID NOT NULL REFERENCES desk_tags(id) ON DELETE CASCADE,
            PRIMARY KEY (job_id, tag_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS job_tags_tag_id ON job_tags (tag_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS candidate_tags (
            candidate_id UUID NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
            tag_id UUID NOT NULL REFERENCES desk_tags(id) ON DELETE CASCADE,
            PRIMARY KEY (candidate_id, tag_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS candidate_tags_tag_id ON candidate_tags (tag_id)")
    op.execute("GRANT ALL ON desk_tags, job_tags, candidate_tags TO app_admin")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS candidate_tags")
    op.execute("DROP TABLE IF EXISTS job_tags")
    op.execute("DROP TABLE IF EXISTS desk_tags")
