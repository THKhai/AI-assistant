# Stage 1: build the Angular UI (frontend/) into static files.
FROM node:24-alpine AS ui
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# angular.json writes to ../src/web/static/app
RUN mkdir -p /src/web/static && npm run build

# Stage 2: the Python app.
FROM python:3.11-slim

WORKDIR /app

# Build tools needed by some Python packages (tokenizers, chromadb)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential tzdata \
    && rm -rf /var/lib/apt/lists/*

# CPU-only torch first: neither the dev PC nor the home server has CUDA.
# Without this, sentence-transformers pulls the CUDA build (+ nvidia libs, several GB).
RUN pip install --no-cache-dir torch==2.12.1 --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=ui /src/web/static/app ./src/web/static/app

# Inside the container the app must listen on all interfaces: Traefik and the healthcheck reach it
# over the container network. Outside Docker the default is 127.0.0.1 (src/core/config.py HOST).
ENV HOST=0.0.0.0

# Ensure runtime data directories exist (volumes will overlay these at runtime)
RUN mkdir -p data/sqlite data/chroma_db data/raw data/logs

# Default: web UI. Override in docker-compose for the bot.
CMD ["python", "main.py", "web"]
