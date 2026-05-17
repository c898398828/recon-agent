"""把 ORM User → agent SessionState,用于复用现有工具。"""
import uuid

from recon_agent.agent.session import SessionState
from recon_agent.shared.orm import User


def session_from_user(user: User, *, trace_id: str | None = None) -> SessionState:
    return SessionState(
        session_id=str(uuid.uuid4()),
        trace_id=trace_id or str(uuid.uuid4()),
        user={"id": user.id, "role": user.role, "name": user.name},
    )
