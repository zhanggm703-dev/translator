# Organization: zhanggaoming
# =========================
# 后端 Dockerfile
# =========================
FROM python:3.11-slim

WORKDIR /app

# ── 系统依赖（OCR）──
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-jpn tesseract-ocr-chi-sim \
    && rm -rf /var/lib/apt/lists/*

# ── Python 依赖 ──
COPY requirements.txt .
ARG PIP_INDEX_URL
RUN if [ -n "$PIP_INDEX_URL" ]; then \
        pip install --no-cache-dir -i "$PIP_INDEX_URL" -r requirements.txt; \
    else \
        pip install --no-cache-dir -r requirements.txt; \
    fi

# ── 源码 ──
COPY . .

# ── 目录 ──
RUN mkdir -p /app/data /app/logs

# ── 健康检查 ──
HEALTHCHECK --interval=10s --timeout=5s --retries=10 --start-period=15s \
    CMD python3 -c "import socket; s=socket.socket(); s.settimeout(3); s.connect(('127.0.0.1',8000)); s.close()" || exit 1

# ── 启动 ──
# --proxy-headers --forwarded-allow-ips=* : 信任前置 nginx 的 X-Forwarded-For，
# 使 request.client.host 取得真实客户端 IP（backend 无宿主端口，仅经 nginx 代理可达，* 安全）
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips=*"]
