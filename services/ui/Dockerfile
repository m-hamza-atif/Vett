FROM ghcr.io/astral-sh/uv:0.11.33 AS uv
FROM python:3.12-slim AS build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --frozen --no-default-groups --group ui --no-install-project

FROM python:3.12-slim
RUN groupadd --gid 10001 vett && useradd --uid 10001 --gid vett --create-home vett
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY schemas ./schemas
COPY .streamlit ./.streamlit
COPY services/ui/src ./services/ui/src
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1
USER vett
EXPOSE 8501
CMD ["uvicorn", "services.ui.src.server:app", "--host", "0.0.0.0", "--port", "8501"]
