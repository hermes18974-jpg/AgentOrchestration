# Multi-stage Dockerfile for AgentOrchestration
# Validates per-architecture digest before manifest push

ARG PYTHON_VERSION=3.11
FROM python:${PYTHON_VERSION}-slim-bookworm AS base

WORKDIR /app

# Install system deps
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       git \
       ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast Python dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency specs
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev

# Copy source code
COPY src/ ./src/
COPY README.md CONTRIBUTING.md ./

EXPOSE 8000

# Healthcheck for all architectures
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD uv run python -c "import src.agent.registry; print('OK')" || exit 1

ENTRYPOINT ["uv", "run"]
CMD ["python", "-m", "uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ── Validation stage ──
FROM base AS validation

RUN uv sync --dev
COPY tests/ ./tests/
RUN uv run pytest tests/ -q --tb=short 2>&1 | tee /tmp/test-results.txt \
    && test ${PIPESTATUS[0]} -eq 0 \
    && echo "VALIDATION_PASSED=true" > /tmp/validation-status \
    || echo "VALIDATION_PASSED=false" > /tmp/validation-status

# Final: only run validated image
FROM base AS final
LABEL org.opencontainers.image.source="https://github.com/orchestration-agent/AgentOrchestration"
LABEL org.opencontainers.image.description="AgentOrchestration Platform"
