FROM ghcr.io/astral-sh/uv:0.11.33 AS uv
FROM python:3.12-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --frozen --no-default-groups --group kb --no-install-project
# Drop the legacy Chroma Python server before copying the environment to the runtime image.
RUN /app/.venv/bin/python - <<'PY'
from importlib.metadata import distribution
from shutil import rmtree

package = distribution("chromadb").locate_file("chromadb")
server = package / "server"
if server.is_dir():
    rmtree(server)
(package / "app.py").unlink(missing_ok=True)
PY

FROM python:3.12-slim
RUN groupadd --gid 10001 vett && useradd --uid 10001 --gid vett --no-create-home vett \
    && mkdir -p /app/data && chown vett:vett /app/data
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY schemas ./schemas
COPY services/kb_analyst/src ./services/kb_analyst/src
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1
USER vett
EXPOSE 8000
CMD ["uvicorn", "services.kb_analyst.src.app:app", "--host", "0.0.0.0", "--port", "8000"]
