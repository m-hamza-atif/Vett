import hashlib
import json
import os
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError

RATE_LIMIT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""


class Cache:
    def __init__(self, url: str | None = None) -> None:
        self.url = url

    @property
    def redis(self) -> Redis:
        return Redis.from_url(self.url or os.environ["REDIS_URL"], socket_timeout=2, decode_responses=True)

    def limit(self, scope: str, identity: str, limit: int) -> None:
        digest = hashlib.sha256(identity.encode()).hexdigest()
        try:
            with self.redis as redis:
                count = int(redis.eval(RATE_LIMIT, 1, f"vett:rate:{scope}:{digest}", 60))
        except (RedisError, KeyError) as exc:
            raise HTTPException(503, "Rate limiter unavailable") from exc
        if count > limit:
            raise HTTPException(429, "Too many requests", headers={"Retry-After": "60"})

    def verdict(self, owner: UUID, profile_version: int, row: dict[str, Any]) -> dict[str, Any]:
        result = row["result"]
        versions = result["versions"]
        identity = json.dumps([str(owner), result["idea_id"], result["version"], profile_version,
                               versions, os.getenv("VETT_CACHE_REVISION", "1")], sort_keys=True)
        key = "vett:verdict:" + hashlib.sha256(identity.encode()).hexdigest()
        receipt = {"verdict_result": result, "evidence": row["evidence"], "cache_hit": False}
        try:
            with self.redis as redis:
                cached = redis.get(key)
                if cached is not None:
                    return {**json.loads(cached), "cache_hit": True}
                redis.setex(key, 600, json.dumps(receipt))
        except (RedisError, ValueError, KeyError):
            pass
        return receipt
