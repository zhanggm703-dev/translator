# Organization: zhanggaoming
# =========================
# 构建阶段
# =========================
FROM node:20-slim AS build

WORKDIR /app

# 安装 pnpm
RUN corepack enable && corepack prepare pnpm@9.15.4 --activate

# 先复制依赖文件（利用 Docker 缓存）
COPY package.json pnpm-lock.yaml ./

# 安装依赖（lock 文件不一致直接报错，不要 fallback）
RUN pnpm install --frozen-lockfile

# 复制源码
COPY . .

# 构建（支持传入环境变量）
ARG VITE_API_BASE_URL
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN pnpm run build

# 清理 pnpm store
RUN pnpm store prune

# =========================
# 生产阶段
# =========================
FROM nginx:1.27-alpine

# 安装 curl 用于健康检查
RUN apk add --no-cache curl

# 降低 nginx 日志噪音：error_log 级别 notice → warn（抑制 "start worker process" 等 notice 噪音，保留 warn/error）
RUN sed -i 's|/var/log/nginx/error.log notice;|/var/log/nginx/error.log warn;|' /etc/nginx/nginx.conf

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

# 健康检查
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost/health || exit 1

EXPOSE 80
