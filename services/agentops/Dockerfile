FROM ghcr.io/astral-sh/uv:0.11.33 AS uv
FROM python:3.12-slim AS build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --frozen --no-default-groups --group data --no-install-project

FROM python:3.12-slim
RUN groupadd --gid 10001 vett && useradd --uid 10001 --gid vett --no-create-home vett \
    && mkdir -p /app/data/traces && chown -R vett:vett /app/data
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY schemas ./schemas
COPY services/data_store ./services/data_store
COPY services/agentops/src ./services/agentops/src
COPY services/agents_orch/src ./services/agents_orch/src
COPY services/scorer_verdict/src/engine.py ./services/scorer_verdict/src/engine.py
COPY config/verdict_rules.yaml ./config/verdict_rules.yaml
COPY prompts/debate_v1.txt ./prompts/debate_v1.txt
COPY prompts/critic_v1.txt ./prompts/critic_v1.txt
COPY prompts/gap_critic_v1.txt ./prompts/gap_critic_v1.txt
COPY data/cards_snapshot.jsonl ./baseline/cards_snapshot.jsonl
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1 AGENTOPS_SNAPSHOT_PATH=/app/baseline/cards_snapshot.jsonl
USER vett
EXPOSE 8000
CMD ["uvicorn", "services.agentops.src.app:app", "--host", "0.0.0.0", "--port", "8000"]
