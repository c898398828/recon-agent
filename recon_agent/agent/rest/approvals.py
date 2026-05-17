"""GET /api/approvals + POST /api/approvals/{id}/decide
   仅 supervisor 角色可访问。"""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.orm import PendingApproval, User

from ._session_builder import session_from_user
from .deps import get_session, require_supervisor
from .schemas import DecideIn, PendingApprovalOut

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


def _registry():
    # Defer import 避免 circular (与 recon.py 同模式)
    from ..app import _build_registry
    return _build_registry()


@router.get("", response_model=list[PendingApprovalOut])
async def list_approvals(
    status_: str = Query(default="pending", alias="status"),
    limit: int = Query(default=50, ge=1, le=500),
    user: User = Depends(require_supervisor),
    s: AsyncSession = Depends(get_session),
) -> list[PendingApprovalOut]:
    rows = (await s.execute(
        select(PendingApproval)
        .where(PendingApproval.status == status_)
        .order_by(desc(PendingApproval.requested_at))
        .limit(limit)
    )).scalars().all()
    return [PendingApprovalOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/{approval_id}/decide")
async def decide(
    approval_id: UUID,
    body: DecideIn,
    user: User = Depends(require_supervisor),
    s: AsyncSession = Depends(get_session),
):
    pa = await s.get(PendingApproval, approval_id)
    if pa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "approval not found")
    if pa.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"already {pa.status}")

    result = None
    if body.approved:
        tool = _registry().find(pa.tool_name)
        if tool is None:
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                                f"tool {pa.tool_name!r} not in registry")
        session = session_from_user(user, trace_id=pa.trace_id)
        result = await tool.call(pa.tool_input, session)
        pa.status = "approved"
    else:
        pa.status = "denied"

    pa.reviewed_by = user.id
    pa.reviewed_at = datetime.now(timezone.utc)
    pa.decision_note = body.note
    await s.commit()
    return {"status": pa.status, "result": result}
