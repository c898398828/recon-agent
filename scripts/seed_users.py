"""Seed alice (accountant) and bob (supervisor) into users table.

Idempotent — running again won't dup, just updates password if needed.
Usage:
    py scripts/seed_users.py
"""
import asyncio

from sqlalchemy import select

from recon_agent.shared.auth import hash_password
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import User


SEED = [
    {"id": "alice", "name": "Alice Wang", "role": "accountant",  "password": "alice123"},
    {"id": "bob",   "name": "Bob Chen",   "role": "supervisor",  "password": "bob123"},
]


async def main() -> None:
    async with SessionLocal() as s:
        for u in SEED:
            existing = (await s.execute(select(User).where(User.id == u["id"]))).scalars().first()
            if existing is None:
                s.add(User(
                    id=u["id"], name=u["name"], role=u["role"],
                    password_hash=hash_password(u["password"]),
                ))
                print(f"[seed] {u['id']} ({u['role']}) created")
            else:
                existing.password_hash = hash_password(u["password"])
                existing.role = u["role"]
                existing.name = u["name"]
                print(f"[seed] {u['id']} ({u['role']}) password reset")
        await s.commit()
    print("[seed] done")


if __name__ == "__main__":
    asyncio.run(main())
