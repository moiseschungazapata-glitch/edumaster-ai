"""Shared API rate limit counters (never exposed to browser roles)."""
import sqlalchemy as sa
from alembic import op

revision = "0009_shared_rate_limit"
down_revision = "0008_notifications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "request_rate_limits",
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("bucket", sa.BigInteger(), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("key_hash", "bucket"),
        sa.CheckConstraint("hits >= 1", name="valid_rate_limit_hits"),
    )
    op.create_index("ix_request_rate_limits_bucket", "request_rate_limits", ["bucket"])
    op.execute("ALTER TABLE public.request_rate_limits ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_index("ix_request_rate_limits_bucket", table_name="request_rate_limits")
    op.drop_table("request_rate_limits")
