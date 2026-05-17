"""GET /api/recon (list + filter) + /{recon_id} (detail)
   POST /api/recon/{recon_id}/confirm + /reject  (在 Task 1.9 加)"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.agent.permissions import PermissionEngine
from recon_agent.shared.orm import PendingApproval, ReconResult, User

from ._session_builder import session_from_user
from .deps import get_current_user, get_session, require_accountant
from .schemas import ConfirmIn, RejectIn, ReconListOut, ReconOut

router = APIRouter(prefix="/api/recon", tags=["recon"])


# 单例:复用 app.py 内的工厂
def _perm() -> PermissionEngine:
    from ..app import _build_default_rules
    return PermissionEngine(rules=_build_default_rules())


def _registry():
    from ..app import _build_registry
    return _build_registry()


@router.get("", response_model=ReconListOut)
async def list_recon(
    status_: str | None = Query(default=None, alias="status"),
    type_: str | None = Query(default=None, alias="type"),
    batch_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> ReconListOut:
    stmt = select(ReconResult)
    count_stmt = select(func.count(ReconResult.recon_id))
    if status_:
        stmt = stmt.where(ReconResult.status == status_)
        count_stmt = count_stmt.where(ReconResult.status == status_)
    if type_:
        stmt = stmt.where(ReconResult.diff_type == type_)
        count_stmt = count_stmt.where(ReconResult.diff_type == type_)
    if batch_id:
        stmt = stmt.where(ReconResult.batch_id == batch_id)
        count_stmt = count_stmt.where(ReconResult.batch_id == batch_id)

    total = (await s.execute(count_stmt)).scalar_one()
    rows = (await s.execute(
        stmt.order_by(desc(ReconResult.recon_id)).limit(limit).offset(offset)
    )).scalars().all()
    return ReconListOut(
        items=[ReconOut.model_validate(r, from_attributes=True) for r in rows],
        total=total,
    )


@router.get("/{recon_id}", response_model=ReconOut)
async def get_recon(
    recon_id: str,
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> ReconOut:
    r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == recon_id))).scalars().first()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "recon not found")
    return ReconOut.model_validate(r, from_attributes=True)


@router.post("/{recon_id}/confirm")
async def confirm(
    recon_id: str,
    body: ConfirmIn,
    user: User = Depends(require_accountant),
    s: AsyncSession = Depends(get_session),
):
    tool_input = {"recon_id": recon_id, "amount": float(body.amount), "note": body.note or ""}
    perm = _perm().check("confirm_diff", tool_input, {"id": user.id, "role": user.role})

    if perm.is_deny:
        raise HTTPException(status.HTTP_403_FORBIDDEN, perm.reason)

    if perm.is_ask:
        # 写 pending,202 返回
        trace_id = str(uuid.uuid4())
        pa = PendingApproval(
            recon_id=recon_id, tool_name="confirm_diff",
            tool_input=tool_input, requested_by=user.id,
            trace_id=trace_id, status="pending",
        )
        s.add(pa)
        await s.commit()
        return JSONResponse(status_code=202, content={
            "status": "pending_approval",
            "approval_id": str(pa.id),
            "reason": perm.reason,
        })

    # allow:同步调
    session = session_from_user(user)
    tool = _registry().find("confirm_diff")
    result = await tool.call(tool_input, session)
    return {"status": "executed", "result": result}


@router.post("/{recon_id}/reject")
async def reject(
    recon_id: str,
    body: RejectIn,
    user: User = Depends(require_accountant),
    s: AsyncSession = Depends(get_session),
):
    # reject_classification 工具 — 当前权限规则没拦截,直接执行
    tool_input = {"recon_id": recon_id, "reason": body.note or "user reject"}
    session = session_from_user(user)
    tool = _registry().find("reject_classification")
    result = await tool.call(tool_input, session)
    return {"status": "rejected", "result": result}
