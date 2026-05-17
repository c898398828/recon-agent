import uuid
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import (
    String, DateTime, Date, Numeric, JSON, Integer, Float, BigInteger, Boolean,
    ForeignKey, Index, func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from pgvector.sqlalchemy import Vector


class Base(DeclarativeBase):
    pass


class BizEvent(Base):
    __tablename__ = "biz_event"
    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    biz_key: Mapped[str] = mapped_column(String, index=True)
    event_type: Mapped[str] = mapped_column(String)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    currency: Mapped[str] = mapped_column(String(3), default="CNY")


class FinEntry(Base):
    __tablename__ = "fin_entry"
    entry_id: Mapped[str] = mapped_column(String, primary_key=True)
    biz_key: Mapped[str] = mapped_column(String, index=True)
    subject_code: Mapped[str] = mapped_column(String)
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    post_date: Mapped[date] = mapped_column(Date)


class ReconBatch(Base):
    __tablename__ = "recon_batch"
    batch_id: Mapped[str] = mapped_column(String, primary_key=True)
    trigger_type: Mapped[str] = mapped_column(String)
    trigger_user: Mapped[str | None] = mapped_column(String, nullable=True)
    trigger_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String, default="running")
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ReconResult(Base):
    __tablename__ = "recon_result"
    recon_id: Mapped[str] = mapped_column(String, primary_key=True)
    batch_id: Mapped[str] = mapped_column(String, ForeignKey("recon_batch.batch_id"))
    trace_id: Mapped[str] = mapped_column(String, index=True)
    biz_keys: Mapped[list] = mapped_column(JSON)
    entry_ids: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String)
    diff_type: Mapped[str | None] = mapped_column(String, nullable=True)
    diff_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    match_path: Mapped[dict] = mapped_column(JSON)
    reviewed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"
    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    target: Mapped[str | None] = mapped_column(String, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class MapRule(Base):
    __tablename__ = "map_rules"
    rule_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conditions: Mapped[dict] = mapped_column(JSON)
    subject_code: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class DiffHistory(Base):
    __tablename__ = "diff_history"
    recon_id: Mapped[str] = mapped_column(String, primary_key=True)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1024), nullable=True)
    diff_type: Mapped[str | None] = mapped_column(String, nullable=True)
    resolution: Mapped[str | None] = mapped_column(String, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))  # 'accountant' | 'supervisor'
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PendingApproval(Base):
    __tablename__ = "pending_approvals"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recon_id: Mapped[str | None] = mapped_column(String, ForeignKey("recon_result.recon_id"), nullable=True)
    tool_name: Mapped[str] = mapped_column(String(50))
    tool_input: Mapped[dict] = mapped_column(JSONB)
    requested_by: Mapped[str] = mapped_column(String(50), ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(20), default="pending")
    reviewed_by: Mapped[str | None] = mapped_column(String(50), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String, nullable=True)
    trace_id: Mapped[str] = mapped_column(String)
