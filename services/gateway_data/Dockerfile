FROM ghcr.io/astral-sh/uv:0.11.33 AS uv
FROM python:3.12-slim AS build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --frozen --no-default-groups --group data --group gateway --no-install-project

FROM python:3.12-slim
RUN groupadd --gid 10001 vett && useradd --uid 10001 --gid vett --no-create-home vett \
    && mkdir -p /app/data/traces && chown -R vett:vett /app/data
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY schemas ./schemas
COPY services/data_store ./services/data_store
COPY services/gateway_data/src ./services/gateway_data/src
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1
USER vett
EXPOSE 8000
CMD ["uvicorn", "services.gateway_data.src.app:app", "--host", "0.0.0.0", "--port", "8000"]
