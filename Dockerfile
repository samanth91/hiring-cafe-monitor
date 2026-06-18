FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HCM_DATA_DIR=/data \
    HCM_CONFIG=/data/config.json \
    HCM_PROFILE=/data/profile.json \
    HCM_DB=/data/jobs.db \
    HCM_RESUME_DIR=/resume \
    HCM_DISABLE_MACOS_NOTIFY=true \
    HCM_API_HOST=0.0.0.0 \
    HCM_API_PORT=8080

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium

COPY *.py ./
COPY docker/ ./docker/
COPY context/ ./context/
COPY resume-templates/ ./resume-templates/

RUN chmod +x /app/docker/entrypoint.sh

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

VOLUME ["/data", "/resume"]

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["serve"]