# 多阶段构建：Stage 1 构建前端 dist，Stage 2 运行后端并挂载静态资源
# 构建：docker compose build
# 运行：docker compose up

# ── Stage 1: 前端构建 ──────────────────────────────────────────────
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend
COPY web_crawler/frontend/package.json web_crawler/frontend/package-lock.json* ./
RUN npm ci || npm install
COPY web_crawler/frontend/ ./
RUN npm run build

# ── Stage 2: 后端运行环境 ──────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app/backend

# Playwright 所需的系统依赖（libnss3 / libatk 等）
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 \
        libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
        libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2 \
        fonts-liberation libx11-xcb1 \
    && rm -rf /var/lib/apt/lists/*

# 依赖优先复制，利用 Docker 层缓存
COPY web_crawler/backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install chromium

# 复制后端代码与前端构建产物
COPY web_crawler/backend/ ./
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

# 持久化目录（output 归档 / logs / sqlite db）
RUN mkdir -p /app/backend/output /app/backend/logs

ENV PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["python", "main.py", "--host", "0.0.0.0", "--port", "8000"]
