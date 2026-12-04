import hashlib
import json
import os

import httpx
from pydantic import TypeAdapter
from redis import Redis
from redis.exceptions import RedisError

from schemas import EvidenceItem
from schemas.usage import usage
from schemas.workflows import WorkflowRequest

EVIDENCE: TypeAdapter[list[EvidenceItem]] = TypeAdapter(list[EvidenceItem])


def cached_search(services, query: str, workflow: WorkflowRequest) -> list[EvidenceItem]:
    url = os.getenv("REDIS_URL")
    if not url:
        return services.search(query)
    try:
        response = services.http.get(services.endpoint("KB_URL", "/revision"), timeout=3)
        response.raise_for_status()
        revision = response.json()["revision"]
    except (KeyError, ValueError, httpx.HTTPError):
        return services.search(query)
    identity = [workflow.profile.model_dump(mode="json"), workflow.profile_version,
                os.getenv("VETT_RUBRIC_VERSION", "v1"), os.getenv("VETT_CACHE_REVISION", "1"),
                os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"), revision, "focused-query-v2", query[:2000], 12]
    key = "vett:retrieval:" + hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    with Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1) as cache:
        try:
            value = cache.get(key)
            if value is not None:
                cached = EVIDENCE.validate_json(value)
                observed = usage.get()
                if observed is not None:
                    observed.cache_hit = True
                return cached
        except (RedisError, ValueError):
            pass
        result = services.search(query)
        try:
            cache.setex(key, 180, EVIDENCE.dump_json(result))
        except RedisError:
            pass
        return result
