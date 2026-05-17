"""GET /api/batches — 列出最近的对账批次。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from recon_agent.shared.orm import ReconBatch, User

from .deps import get_current_user, get_session
from .schemas import BatchOut

router = APIRouter(prefix="/api/batches", tags=["batches"])


@router.get("", response_model=list[BatchOut])
async def list_batches(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> list[BatchOut]:
    rows = (await s.execute(
        select(ReconBatch).order_by(desc(ReconBatch.started_at)).limit(limit)
    )).scalars().all()
    return [
        BatchOut(
            batch_id=r.batch_id, status=r.status,
            started_at=r.started_at, finished_at=r.finished_at,
            summary=r.summary, trigger_type=r.trigger_type,
        )
        for r in rows
    ]


@router.get("/{batch_id}", response_model=BatchOut)
async def get_batch(
    batch_id: str,
    user: User = Depends(get_current_user),
    s: AsyncSession = Depends(get_session),
) -> BatchOut:
    from fastapi import HTTPException, status as st
    r = await s.get(ReconBatch, batch_id)
    if r is None:
        raise HTTPException(st.HTTP_404_NOT_FOUND, "batch not found")
    return BatchOut(
        batch_id=r.batch_id, status=r.status,
        started_at=r.started_at, finished_at=r.finished_at,
        summary=r.summary, trigger_type=r.trigger_type,
    )
