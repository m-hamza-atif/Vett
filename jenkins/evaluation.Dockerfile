FROM ghcr.io/astral-sh/uv:0.11.33 AS uv
FROM python:3.12-slim AS build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --frozen --no-default-groups --group kb --group scouts --group dev --no-install-project
RUN /app/.venv/bin/python - <<'PY'
from importlib.metadata import distribution
from shutil import rmtree

package = distribution("chromadb").locate_file("chromadb")
rmtree(package / "server", ignore_errors=True)
(package / "app.py").unlink(missing_ok=True)
PY

FROM python:3.12-slim
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY schemas ./schemas
COPY services/kb_analyst/src ./services/kb_analyst/src
COPY services/scouts_tools/src ./services/scouts_tools/src
COPY services/agents_orch/src ./services/agents_orch/src
COPY services/scorer_verdict/src ./services/scorer_verdict/src
COPY config ./config
COPY prompts ./prompts
COPY rubrics ./rubrics
COPY data/cards_snapshot.jsonl ./data/cards_snapshot.jsonl
COPY eval/retrieval ./eval/retrieval
COPY jobs/evaluation/test_agent_replay.py jobs/evaluation/test_verdict.py ./jobs/evaluation/
COPY scripts/kubernetes/evaluate.py ./scripts/kubernetes/evaluate.py
COPY pyproject.toml ./
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["python", "scripts/kubernetes/evaluate.py"]
