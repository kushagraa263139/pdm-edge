# Stage 1: Build React + Vite dashboard
FROM node:20-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python 3.12 runtime (FastAPI + OPC UA + ML + Agent)
FROM python:3.12-slim
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/app/outputs/demo/ui.db

COPY requirements.txt requirements-llm.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-llm.txt "scikit-learn==1.9.1"

COPY . .
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Preserve CRLF line endings on the frozen baseline artifact so its SHA-256 matches pipeline_validation.json on Linux
RUN python -c "import hashlib, pathlib; p = pathlib.Path('models/baselines/bl_initial_train.json'); p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')); assert hashlib.sha256(p.read_bytes()).hexdigest() == '13d92a27f6d99f7c0bc56222d80e4218225e6b24cf6e3e057a2eaa86aa2ab43a'"

RUN mkdir -p /app/outputs/demo

EXPOSE 8000

CMD ["sh", "-c", "python main.py serve --host 0.0.0.0 --port ${PORT:-8000}"]
