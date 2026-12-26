"""Allow long questions and answers."""

from alembic import op
import sqlalchemy as sa

revision = "f2b14cc97d30"
down_revision = "a5bb51e4eaee"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("messages", "text", existing_type=sa.String(1000), type_=sa.Text())


def downgrade() -> None:
    # Prevent writes between the length check and the narrowing conversion.
    op.execute("LOCK TABLE messages IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM messages WHERE char_length(text) > 1000) THEN
                RAISE EXCEPTION 'Cannot downgrade: messages exceed 1000 characters';
            END IF;
        END $$;
    """)
    op.alter_column("messages", "text", existing_type=sa.Text(), type_=sa.String(1000))
