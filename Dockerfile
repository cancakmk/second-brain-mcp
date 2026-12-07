FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BRAIN_HOST=0.0.0.0 \
    BRAIN_PORT=8765 \
    BRAIN_VAULT_DIR=/data/vault \
    BRAIN_DB_PATH=/data/db/brain.db \
    BRAIN_SKILLS_DIR=/app/skills

COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY skills/ ./skills/

RUN pip install --no-cache-dir . && \
    mkdir -p /data/vault /data/db

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health')" || exit 1

CMD ["brain", "serve"]
