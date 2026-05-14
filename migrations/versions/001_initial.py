"""initial schema

Revision ID: 001
Revises:
Create Date: 2026-05-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "biz_event",
        sa.Column("event_id", sa.String, primary_key=True),
        sa.Column("biz_key", sa.String, nullable=False, index=True),
        sa.Column("event_type", sa.String, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tax_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="CNY"),
    )

    op.create_table(
        "fin_entry",
        sa.Column("entry_id", sa.String, primary_key=True),
        sa.Column("biz_key", sa.String, nullable=False, index=True),
        sa.Column("subject_code", sa.String, nullable=False),
        sa.Column("debit", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("credit", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("post_date", sa.Date, nullable=False),
    )

    op.create_table(
        "recon_batch",
        sa.Column("batch_id", sa.String, primary_key=True),
        sa.Column("trigger_type", sa.String, nullable=False),
        sa.Column("trigger_user", sa.String, nullable=True),
        sa.Column("trigger_reason", sa.String, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String, nullable=False, server_default="running"),
        sa.Column("summary", sa.JSON, nullable=True),
        sa.Column("error", sa.JSON, nullable=True),
    )

    op.create_table(
        "recon_result",
        sa.Column("recon_id", sa.String, primary_key=True),
        sa.Column("batch_id", sa.String, sa.ForeignKey("recon_batch.batch_id"), nullable=False),
        sa.Column("trace_id", sa.String, nullable=False, index=True),
        sa.Column("biz_keys", sa.JSON, nullable=False),
        sa.Column("entry_ids", sa.JSON, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("diff_type", sa.String, nullable=True),
        sa.Column("diff_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0"),
        sa.Column("match_path", sa.JSON, nullable=False),
        sa.Column("reviewed_by", sa.String, nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "audit_log",
        sa.Column("audit_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("trace_id", sa.String, nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("actor", sa.String, nullable=False),
        sa.Column("action", sa.String, nullable=False),
        sa.Column("target", sa.String, nullable=True),
        sa.Column("payload", sa.JSON, nullable=True),
        sa.Column("ip_addr", postgresql.INET, nullable=True),
    )
    op.create_index("idx_audit_trace_ts", "audit_log", ["trace_id", "ts"])

    op.create_table(
        "map_rules",
        sa.Column("rule_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("conditions", sa.JSON, nullable=False),
        sa.Column("subject_code", sa.String, nullable=False),
        sa.Column("version", sa.Integer, server_default="1"),
        sa.Column("approved_by", sa.String, nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active", sa.Boolean, server_default=sa.true()),
    )
    op.create_index(
        "idx_map_active", "map_rules", ["active"],
        postgresql_where=sa.text("active = true"),
    )

    op.create_table(
        "diff_history",
        sa.Column("recon_id", sa.String, primary_key=True),
        sa.Column("embedding", Vector(1024), nullable=True),
        sa.Column("diff_type", sa.String, nullable=True),
        sa.Column("resolution", sa.String, nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    for t in ("diff_history", "map_rules", "audit_log", "recon_result",
              "recon_batch", "fin_entry", "biz_event"):
        op.drop_table(t)
