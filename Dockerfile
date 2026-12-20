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

# Ensure runtime data directories exist (volumes will overlay these at runtime)
RUN mkdir -p data/sqlite data/chroma_db data/raw data/logs

# Default: web UI. Override in docker-compose for the bot.
CMD ["python", "main.py", "web"]
