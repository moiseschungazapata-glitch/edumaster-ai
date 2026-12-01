"""Record authorized exceptions to route progression."""
import sqlalchemy as sa
from alembic import op

revision = "0007_path_exceptions"
down_revision = "0006_academic_completion"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("path_exceptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("path_id", sa.Uuid(), sa.ForeignKey("learning_paths.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("profiles.id"), nullable=False),
        sa.Column("course_id", sa.Uuid(), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("granted_by", sa.Uuid(), sa.ForeignKey("profiles.id"), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("path_id", "student_id", "course_id"))
    op.create_index("ix_path_exceptions_student", "path_exceptions", ["student_id", "course_id"])
    op.execute("ALTER TABLE public.path_exceptions ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_index("ix_path_exceptions_student", table_name="path_exceptions")
    op.drop_table("path_exceptions")
