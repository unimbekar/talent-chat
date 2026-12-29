"""Model readings of how well a résumé covers a job's technical requirements."""

from alembic import op

revision = "0021_match_judgments"
down_revision = "0020_application_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS match_judgments (
            candidate_id UUID NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
            job_id UUID NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            stamp TEXT NOT NULL,
            ratings JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (candidate_id, job_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS match_judgments_job_id ON match_judgments (job_id)")
    op.execute("GRANT ALL ON match_judgments TO app_admin")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS match_judgments")
