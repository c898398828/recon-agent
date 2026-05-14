import asyncio
from functools import wraps


def with_retry(max_attempts: int = 3, base_delay: float = 1.0):
    def deco(fn):
        @wraps(fn)
        async def wrapper(*a, **kw):
            attempt, delay = 0, base_delay
            while True:
                try:
                    return await fn(*a, **kw)
                except Exception:
                    attempt += 1
                    if attempt >= max_attempts:
                        raise
                    await asyncio.sleep(delay)
                    delay *= 4

        return wrapper

    return deco
