# syntax=docker/dockerfile:1

FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=America/Sao_Paulo

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

# ---- Stage 0: Studio Web static build (Vite + React + TS) ----
FROM node:22-slim AS studio-build

WORKDIR /studio
COPY studio/package*.json ./
RUN npm ci
COPY studio ./
RUN npm run build

# ---- Target 1: Control Plane API & Telegram HITL Bot (leve) ----
FROM base AS api

COPY requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt

COPY config ./config
COPY src ./src
COPY --from=studio-build /studio/dist ./studio/dist

EXPOSE 8000
CMD ["uvicorn", "src.app:app", "--host", "0.0.0.0", "--port", "8000"]

# ---- Target 2: Pipeline Worker (Audio FFmpeg + Remotion/Chromium + Publish) ----
FROM base AS worker

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ffmpeg \
    gnupg \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcairo2 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libpango-1.0-0 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-api.txt requirements-worker.txt ./
RUN pip install --no-cache-dir -r requirements-worker.txt

COPY renderer/package*.json ./renderer/
RUN cd renderer && npm ci && npx remotion browser ensure

COPY config ./config
COPY src ./src
COPY renderer ./renderer

CMD ["python", "-m", "src.workers.pipeline_worker"]