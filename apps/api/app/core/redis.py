from contextlib import asynccontextmanager

import redis.asyncio as redis
from redis.asyncio import Redis

from app.core.config import get_settings

settings = get_settings()

_redis_client: Redis | None = None


async def init_redis() -> None:
    global _redis_client
    _redis_client = redis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
    )


async def close_redis() -> None:
    global _redis_client
    if _redis_client:
        await _redis_client.close()
        _redis_client = None


@asynccontextmanager
async def get_redis() -> Redis:
    if _redis_client is None:
        await init_redis()
    try:
        yield _redis_client
    except Exception:
        await close_redis()
        await init_redis()
        yield _redis_client


def get_redis_client() -> Redis | None:
    return _redis_client