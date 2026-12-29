"""Proposal jobs can carry a submission deadline."""

from alembic import op

revision = "0022_proposal_deadline"
down_revision = "0021_match_judgments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS proposal_deadline DATE")


def downgrade() -> None:
    op.execute("ALTER TABLE jobs DROP COLUMN IF EXISTS proposal_deadline")
