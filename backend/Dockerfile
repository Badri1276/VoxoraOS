FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VOXORA_DATABASE_URL=sqlite:////data/voxoraos.db

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN pip install --upgrade pip \
    && pip install -r requirements.txt \
    && groupadd --system --gid 10001 voxora \
    && useradd --system --uid 10001 --gid voxora --home-dir /app voxora \
    && mkdir -p /data \
    && chown voxora:voxora /data

COPY automation_schema.py call_recovery.py call_routes.py call_service.py \
     database.py document_extraction.py employee_routes.py knowledge_routes.py \
     knowledge_service.py lead_routes.py lead_service.py main.py models.py \
     schemas.py schema_migrations.py tenant_security.py workflow_routes.py workflow_service.py ./
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations

USER 10001:10001

EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health/live', timeout=3)" || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
