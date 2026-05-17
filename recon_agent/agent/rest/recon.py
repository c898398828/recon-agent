"""GET /api/recon (list + filter) + /{recon_id} (detail)
   POST /api/recon/{recon_id}/confirm + /reject  (在 Task 1.9 加)"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.orm import ReconResult, User

from .deps import get_current_user, get_session
from .schemas import ReconListOut, ReconOut

router = APIRouter(prefix="/api/recon", tags=["recon"])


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
