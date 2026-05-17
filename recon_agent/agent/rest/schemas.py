"""Pydantic request/response models for REST API."""
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: str
    name: str
    role: str


class LoginOut(BaseModel):
    token: str
    user: UserOut


class BatchOut(BaseModel):
    batch_id: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    summary: dict | None
    trigger_type: str


class ReconOut(BaseModel):
    recon_id: str
    batch_id: str
    trace_id: str
    biz_keys: list[str]
    entry_ids: list[str]
    status: str
    diff_type: str | None
    diff_amount: Decimal | None
    confidence: float | None
    match_path: dict | None
    reviewed_by: str | None
    reviewed_at: datetime | None


class ReconListOut(BaseModel):
    items: list[ReconOut]
    total: int


class ConfirmIn(BaseModel):
    amount: Decimal = Field(..., description="差异金额(用于权限引擎判定 >= 1 万)")
    note: str | None = None


class RejectIn(BaseModel):
    note: str | None = None


class PendingApprovalOut(BaseModel):
    id: UUID
    recon_id: str | None
    tool_name: str
    tool_input: dict
    requested_by: str
    requested_at: datetime
    status: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    decision_note: str | None
    trace_id: str


class DecideIn(BaseModel):
    approved: bool
    note: str | None = None
