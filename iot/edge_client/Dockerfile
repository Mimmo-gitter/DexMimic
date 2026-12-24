FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EDGE_DATA_DIR=/data

RUN mkdir -p /data

COPY pyproject.toml uv.lock* ./
COPY src ./src
RUN uv sync --no-dev

EXPOSE 8090

CMD ["uv", "run", "--no-sync", "uvicorn", "dexmimic_iot.main:app", "--host", "0.0.0.0", "--port", "8090"]
