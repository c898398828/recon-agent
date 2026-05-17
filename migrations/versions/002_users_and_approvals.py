"""users and pending_approvals

Revision ID: 002
Revises: 001
Create Date: 2026-05-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('accountant', 'supervisor')", name="users_role_check"),
    )

    op.create_table(
        "pending_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("recon_id", sa.String, sa.ForeignKey("recon_result.recon_id"), nullable=True),
        sa.Column("tool_name", sa.String(50), nullable=False),
        sa.Column("tool_input", postgresql.JSONB, nullable=False),
        sa.Column("requested_by", sa.String(50), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", sa.String(50), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text, nullable=True),
        sa.Column("trace_id", sa.String, nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'denied')", name="pa_status_check"),
    )
    op.create_index("idx_pa_status_time", "pending_approvals", ["status", "requested_at"])
    op.create_index("idx_pa_requested_by", "pending_approvals", ["requested_by"])
    op.create_index("idx_pa_recon_id", "pending_approvals", ["recon_id"])

    # 给 agent_role 授权(新表)
    op.execute("GRANT SELECT, INSERT, UPDATE ON pending_approvals TO agent_role")
    op.execute("GRANT SELECT ON users TO agent_role")


def downgrade() -> None:
    op.drop_table("pending_approvals")
    op.drop_table("users")
