# One image, two roles:
#   API (default):         uvicorn copilot.api:app
#   Scheduled refresh job: python -m copilot.refresh   (set as the job's command)
# Data lives on a mounted Azure Files share at /data, shared by both; SQLite caches stay local.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    COPILOT_DATA_DIR=/data \
    COPILOT_CACHE_DIR=/tmp/copilot-cache

WORKDIR /app
COPY pyproject.toml README.md ./
COPY copilot ./copilot
COPY eval ./eval
RUN pip install ".[azure]" \
    && useradd --create-home --uid 10001 copilot \
    && mkdir -p /data /tmp/copilot-cache \
    && chown -R copilot /data /tmp/copilot-cache

USER copilot
EXPOSE 8000
CMD ["uvicorn", "copilot.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
