"""Store recipient-scoped notifications and delivery preferences."""
import sqlalchemy as sa
from alembic import op

revision = "0008_notifications"
down_revision = "0007_path_exceptions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("academic_events", sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("profiles.id"), nullable=True))
    op.add_column("academic_events", sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("academic_events", sa.Column("correlation_id", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")))
    op.create_table("notifications",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("academic_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("institution_id", sa.Uuid(), sa.ForeignKey("institutions.id"), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), sa.ForeignKey("profiles.id"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "recipient_id"))
    op.create_index("ix_notifications_recipient", "notifications", ["recipient_id", "id"])
    op.create_table("notification_settings",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("profiles.id"), primary_key=True),
        sa.Column("muted", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table("study_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("enrollment_id", sa.Uuid(), sa.ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lesson_id", sa.Uuid(), sa.ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("duration_seconds", sa.Integer()))
    op.create_index("uq_study_session_active", "study_sessions", ["enrollment_id"], unique=True, postgresql_where=sa.text("ended_at IS NULL"))
    op.execute("ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.notification_settings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.study_sessions ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_index("uq_study_session_active", table_name="study_sessions")
    op.drop_table("study_sessions")
    op.drop_table("notification_settings")
    op.drop_index("ix_notifications_recipient", table_name="notifications")
    op.drop_table("notifications")
    op.drop_column("academic_events", "correlation_id")
    op.drop_column("academic_events", "schema_version")
    op.drop_column("academic_events", "subject_id")
