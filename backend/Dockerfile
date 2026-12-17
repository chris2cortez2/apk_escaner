# Una imagen para API y worker. Construir desde la raíz del repo:
#   docker build -f backend/Dockerfile -t alby-backend .
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 ALBY_DATABASE_DIR=/app/database
WORKDIR /app
RUN useradd --create-home --uid 10001 alby
COPY backend/ backend/
COPY database/ database/
RUN pip install ./backend
USER alby
WORKDIR /app/backend
EXPOSE 8000
# API por defecto; el worker usa: command: ["alby-worker"]
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
