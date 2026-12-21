# Stage 1: Build Standalone Alpha frontend
FROM node:22-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY frontend/ ./
RUN npm run build:alpha

# Stage 2: Python runtime serving API + built SPA
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ALPHA_STANDALONE=1 \
    ALPHA_DATA_DIR=/data \
    PORT=8085

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

COPY backend/ /app/backend/
RUN if [ -f /app/backend/requirements-alpha.txt ]; then \
      pip install --no-cache-dir -r /app/backend/requirements-alpha.txt; \
    else \
      pip install --no-cache-dir -r /app/backend/requirements.txt; \
    fi

COPY --from=frontend-build /app/frontend/dist-alpha /app/frontend/dist-alpha

VOLUME ["/data"]
EXPOSE 8085

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8085/api/health || exit 1

WORKDIR /app/backend
CMD ["python", "-u", "-m", "uvicorn", "app.alpha_main:app", "--host", "0.0.0.0", "--port", "8085"]
