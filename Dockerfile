FROM python:3.12-slim AS builder

WORKDIR /build
RUN apt-get update && \
    apt-get install -y --no-install-recommends gcc libffi-dev && \
    rm -rf /var/lib/apt/lists/*
COPY requirements-runtime.txt .
RUN python -m pip install --no-cache-dir --prefix=/install -r requirements-runtime.txt

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

# Refresh security fixes without carrying compilers or kernel headers into runtime.
RUN apt-get update && \
    apt-get upgrade -y && \
    rm -rf /var/lib/apt/lists/* && \
    python -m pip uninstall --yes pip setuptools wheel && \
    groupadd -r appgroup && \
    useradd -r -g appgroup appuser

COPY --from=builder /install /usr/local
COPY --chown=appuser:appgroup . .
USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/', timeout=5).close()" || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
