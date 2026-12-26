# Stage 1: Build Standalone Briefcase frontend
FROM node:22-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY frontend/ ./
RUN npm run build:briefcase

# Stage 2: Python runtime serving API + built SPA
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BRIEFCASE_STANDALONE=1 \
    CREDENZA_APP_SCOPE=briefcase \
    BRIEFCASE_DATA_DIR=/data \
    PORT=8086

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

COPY backend/ /app/backend/
RUN if [ -f /app/backend/requirements-briefcase.txt ]; then \
      pip install --no-cache-dir -r /app/backend/requirements-briefcase.txt; \
    else \
      pip install --no-cache-dir -r /app/backend/requirements.txt; \
    fi

COPY --from=frontend-build /app/frontend/dist-briefcase /app/frontend/dist-briefcase

VOLUME ["/data"]
EXPOSE 8086

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8086/api/health || exit 1

WORKDIR /app/backend
CMD ["python", "-u", "-m", "uvicorn", "app.briefcase_main:app", "--host", "0.0.0.0", "--port", "8086"]
