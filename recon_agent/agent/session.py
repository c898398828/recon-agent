from dataclasses import dataclass, field


@dataclass
class SessionState:
    session_id: str
    trace_id: str
    user: dict  # {id, role, name}
    history: list[dict] = field(default_factory=list)
    current_batch_id: str | None = None
