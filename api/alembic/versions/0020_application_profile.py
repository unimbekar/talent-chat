"""Extra answers a candidate sends with a careers-site application."""

from alembic import op

revision = "0020_application_profile"
down_revision = "0019_desk_tags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE job_applications ADD COLUMN IF NOT EXISTS profile JSONB NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE job_applications DROP COLUMN IF EXISTS profile")
