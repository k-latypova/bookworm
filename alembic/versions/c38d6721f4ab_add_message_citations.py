"""Persist answer citations alongside message text."""

from alembic import op
import sqlalchemy as sa

revision = "c38d6721f4ab"
down_revision = "f2b14cc97d30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("citations", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "citations")
