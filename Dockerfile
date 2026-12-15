# Multi-stage production container for ASCI Core Platform

# Stage 0: Build React frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 1: Build Python dependencies
FROM python:3.11-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# CPU-only torch wheels: the container never uses a GPU, and CUDA wheels add several GB.
RUN pip install --no-cache-dir --prefix=/install \
    --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

# Final runner stage
FROM python:3.11-slim AS runner

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    ASCI_NETWORK_SCALE=v2_india

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd -r asci && useradd -r -g asci -d /app -s /sbin/nologin asci

COPY --from=builder /install /usr/local
COPY --from=frontend-builder /frontend/dist /app/frontend/dist
COPY data /app/data
COPY src /app/src
COPY backend /app/backend
COPY scripts /app/scripts
# Study 6 replays recorded LLM planner responses from local_data/llm_planner_cache (gitignored).
# Mount it at run time; see the Gate G5 command below.
COPY tests /app/tests
COPY pyproject.toml /app/

# Gate G5 reproducibility (offline, from cached seeds):
#   docker run --rm --network none -v "$PWD/artifacts:/app/artifacts" \
#     -v "$PWD/local_data/llm_planner_cache:/app/local_data/llm_planner_cache:ro" asci-core \
#     python scripts/run_all_benchmarks.py --output-dir /app/artifacts/gate_g5

RUN chown -R asci:asci /app

USER asci

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "asci.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

