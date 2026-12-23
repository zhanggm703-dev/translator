#!/bin/bash
# Organization: zhanggaoming
# ============================================================
# start-offline.sh — Translator 离线启动 (增强版)
# 集成 common.sh，离线完整性检查/服务就绪/GPS OOM/DNS检测/启动顺序
# ============================================================
set -o pipefail

_OFFLINE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export SCRIPT_DIR="${_OFFLINE_DIR}"
source "${_OFFLINE_DIR}/scripts/common.sh"
SCRIPT_DIR="${_OFFLINE_DIR}"
LOG_DIR="${SCRIPT_DIR}/logs"
cd "$SCRIPT_DIR"

init_log
acquire_lock "start-offline"
trap release_lock EXIT
parse_common_args "$@"

CACHE_DIR="${SCRIPT_DIR}/cache"
COMPOSE_CMD=""

# ===== 步骤 =====
step() { echo ""; log_step "$1" "$2"; }

# ============================================================
# 1. 离线资源完整性检查
# ============================================================
step "1/10" "离线资源完整性检查"
MISSING=()

# Docker 镜像 tar
if [ -d "$CACHE_DIR/docker" ] && [ -n "$(ls -A "$CACHE_DIR/docker" 2>/dev/null)" ]; then
    TAR_COUNT=$(ls "$CACHE_DIR/docker"/*.tar 2>/dev/null | wc -l)
    log_info "Docker 镜像 tar: ${TAR_COUNT} 个"
    for tarfile in "$CACHE_DIR/docker"/*.tar; do
        [ -f "$tarfile" ] || continue
        if ! tar tf "$tarfile" >/dev/null 2>&1; then
            log_error "损坏: $(basename "$tarfile")"
            MISSING+=("docker:$(basename "$tarfile")")
        fi
    done
else
    log_warn "Docker 镜像缓存为空"
    MISSING+=("docker:无缓存")
fi

# Python wheels
if [ -d "$CACHE_DIR/python" ] && [ -n "$(ls -A "$CACHE_DIR/python" 2>/dev/null)" ]; then
    WHEEL_COUNT=$(find "$CACHE_DIR/python" -name '*.whl' 2>/dev/null | wc -l)
    SOURCE_COUNT=$(find "$CACHE_DIR/python" -name '*.tar.gz' -o -name '*.zip' 2>/dev/null | wc -l)
    log_info "Python 包: ${WHEEL_COUNT} wheel + ${SOURCE_COUNT} source"
else
    log_warn "Python 包缓存为空"
    MISSING+=("python:无缓存")
fi

# Node.js pnpm store
if [ -d "$CACHE_DIR/nodejs" ]; then
    NODE_COUNT=$(find "$CACHE_DIR/nodejs" -type f 2>/dev/null | wc -l)
    log_info "Node.js store: ${NODE_COUNT} 文件"
else
    log_warn "Node.js 缓存为空"
fi

if [ ${#MISSING[@]} -gt 0 ]; then
    log_error "离线资源不完整，请先运行 ./download-deps.sh"
    echo "  缺失项:"
    for m in "${MISSING[@]}"; do echo "    - $m"; done
    [ "$DRY_RUN" = true ] || exit 1
fi

# ============================================================
# 2. Docker 环境检测
# ============================================================
step "2/10" "Docker 环境检测"
detect_docker || { log_error "Docker 不可用"; exit 1; }
detect_compose_cmd || exit 1

# Buildx 检测
if docker buildx version &>/dev/null 2>&1; then
    log_info "Docker Buildx: 可用"
    BUILD_CMD="docker buildx build --load"
else
    BUILD_CMD="docker build"
fi

# ============================================================
# 3. GPU 检测
# ============================================================
step "3/10" "GPU 环境检测"
detect_gpu || true
if [ "$HAS_GPU" = true ]; then
    log_info "GPU OOM 风险: 显存 ${GPU_VRAM_MB}MiB, 需评估模型大小"
    if [ "${GPU_VRAM_MB:-0}" -lt 8000 ]; then
        log_warn "显存 < 8GB，可能导致 OOM"
    fi
fi

# ============================================================
# 4. 磁盘空间检测
# ============================================================
step "4/10" "磁盘空间检测"
check_disk "." 5 || exit 1

# ============================================================
# 5. 加载 Docker 镜像
# ============================================================
step "5/10" "加载 Docker 镜像"
LOADED=0
if [ -d "$CACHE_DIR/docker" ]; then
    for tarfile in "$CACHE_DIR/docker"/*.tar; do
        [ -f "$tarfile" ] || continue
        name=$(basename "$tarfile" .tar)
        if docker image inspect "$name" &>/dev/null 2>&1 || docker image inspect "${name//_/:}" &>/dev/null 2>&1; then
            log_info "✓ 已存在: $name"
        else
            [ "$DRY_RUN" = true ] && { log_info "(dry-run) 加载 $name"; continue; }
            docker load -i "$tarfile" 2>&1 | tail -1 && LOADED=$((LOADED + 1))
            log_info "✓ 加载: $name"
        fi
    done
fi
log_info "镜像加载完成: ${LOADED} 新导入"

# ============================================================
# 6. Docker Volume 检测
# ============================================================
step "6/10" "Docker Volume 检测"
VOLUMES=("translatorv1_minio-data" "translatorv1_redis-data" "translatorv1_postgres-data")
for v in "${VOLUMES[@]}"; do
    if docker volume inspect "$v" &>/dev/null 2>&1; then
        log_info "✓ volume: $v"
    else
        log_info "创建 volume: $v"
        [ "$DRY_RUN" = true ] || docker volume create "$v" 2>/dev/null || true
    fi
done

# Ollama 模型检查
if [ -d "${SCRIPT_DIR}/ollama-models" ]; then
    MODEL_SIZE=$(du -sh "${SCRIPT_DIR}/ollama-models" 2>/dev/null | awk '{print $1}')
    log_info "Ollama 模型目录: ${MODEL_SIZE}"
else
    log_warn "Ollama 模型目录不存在，需下载模型"
fi

# vLLM 模型检查
if docker volume inspect vllm-data &>/dev/null 2>&1; then
    log_info "vLLM volume: 存在"
fi

# ============================================================
# 7. 网络隔离检查
# ============================================================
step "7/10" "网络隔离检查"
if ping -c1 -W2 8.8.8.8 &>/dev/null 2>&1; then
    log_warn "检测到外网连通 (非严格离线模式)"
else
    log_info "外网不通 ✓ (纯离线)"
fi

# DNS 检查
if command_exists nslookup; then
    nslookup localhost &>/dev/null 2>&1 && log_info "DNS: ✓" || log_warn "DNS 不可用"
elif command_exists getent; then
    getent hosts localhost &>/dev/null 2>&1 && log_info "DNS: ✓" || log_warn "DNS 不可用"
fi

# ============================================================
# 8. 停止旧容器
# ============================================================
step "8/10" "停止旧容器"
$COMPOSE_CMD --profile ollama --profile vllm down --remove-orphans --timeout 10 2>/dev/null || true

# ============================================================
# 9. 构建 + 启动
# ============================================================
step "9/10" "构建并启动服务"

# 读取 .env 配置
LOAD_ENGINE="ollama"
if [ -f .env ]; then
    ENGINE_STR=$(grep '^TRANSLATE_ENGINE=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')
    [ -n "$ENGINE_STR" ] && LOAD_ENGINE="$ENGINE_STR"
fi

PROFILE_ARG=""
case "$LOAD_ENGINE" in
    ollama) PROFILE_ARG="--profile ollama" ;;
    vllm)   PROFILE_ARG="--profile vllm" ;;
esac

# 构建后端
log_info "构建后端镜像..."
if [ "$DRY_RUN" = true ]; then
    log_info "(dry-run) docker build -t translatorv1-backend ./backend"
else
    [ -d "$CACHE_DIR/python" ] && [ -n "$(ls -A "$CACHE_DIR/python" 2>/dev/null)" ] || {
        log_error "缺少 Python 离线依赖缓存"; exit 1;
    }
    mkdir -p backend/.offline-cache frontend/.offline-store
    find backend/.offline-cache -mindepth 1 ! -name .keep -exec rm -rf -- {} +
    find frontend/.offline-store -mindepth 1 ! -name .keep -exec rm -rf -- {} +
    cp -a "$CACHE_DIR/python"/. backend/.offline-cache/
    [ -d "$CACHE_DIR/nodejs" ] && cp -a "$CACHE_DIR/nodejs"/. frontend/.offline-store/ || {
        log_error "缺少 pnpm 离线依赖缓存"; rm -rf backend/.offline-cache frontend/.offline-store; exit 1;
    }
    trap 'find "${SCRIPT_DIR}/backend/.offline-cache" -mindepth 1 ! -name .keep -exec rm -rf -- {} + 2>/dev/null || true; find "${SCRIPT_DIR}/frontend/.offline-store" -mindepth 1 ! -name .keep -exec rm -rf -- {} + 2>/dev/null || true; release_lock' EXIT
    docker build --network host -t translatorv1-backend \
        --build-arg PIP_NO_INDEX=true \
        --build-arg PIP_FIND_LINKS=/app/.offline-cache \
        ./backend
fi

# 构建前端
log_info "构建前端镜像..."
if [ -d "$CACHE_DIR/nodejs" ]; then
    export PNPM_STORE_DIR="$CACHE_DIR/nodejs"
fi
if [ "$DRY_RUN" = false ]; then
    $COMPOSE_CMD build --build-arg PNPM_OFFLINE=true frontend
fi

# 启动
log_info "启动服务容器..."
if [ "$DRY_RUN" = false ]; then
    $COMPOSE_CMD $PROFILE_ARG up -d --remove-orphans
fi

# ============================================================
# 10. 服务就绪检测
# ============================================================
step "10/10" "服务就绪检测"

# Redis
log_info "等待 Redis..."
wait_for_container "translatorv1-redis-1" 30 || add_failed "Redis 未就绪"

# PostgreSQL (如果有)
if docker ps --format '{{.Names}}' | grep -q 'postgres'; then
    log_info "等待 PostgreSQL..."
    wait_for_container "translatorv1-postgres-1" 30 || add_failed "PostgreSQL 未就绪"
fi

# MinIO
log_info "等待 MinIO..."
wait_for_container "translatorv1-minio-1" 30 || add_failed "MinIO 未就绪"

# 后端 API
FRONTEND_PORT=80
if [ -f .env ]; then
    PORT_VAL=$(grep '^FRONTEND_PORT=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')
    [ -n "$PORT_VAL" ] && FRONTEND_PORT="$PORT_VAL"
fi
wait_for_health "http://localhost:${FRONTEND_PORT}/api/health" "后端 API" 120 || add_failed "后端 API 未就绪"

# Ollama 模型
if [ "$LOAD_ENGINE" = "ollama" ]; then
    OLLAMA_CONT=$(docker ps --format '{{.Names}}' | grep ollama | head -1)
    if [ -n "$OLLAMA_CONT" ]; then
        MODEL=$(grep '^MODEL=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')
        log_info "等待 Ollama 模型加载..."
        for i in $(seq 1 20); do
            if docker exec "$OLLAMA_CONT" ollama list 2>/dev/null | grep -q "$MODEL"; then
                log_info "Ollama 模型 $MODEL 已就绪"
                break
            fi
            sleep 5
        done
    fi
fi

# vLLM 模型
if [ "$LOAD_ENGINE" = "vllm" ]; then
    log_info "等待 vLLM 模型加载..."
    for i in $(seq 1 40); do
        MODELS=$(curl -s http://localhost:8000/v1/models 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d.get('data',[])))" 2>/dev/null || echo "0")
        if [ "${MODELS:-0}" -gt 0 ]; then
            log_info "vLLM 模型已就绪"
            break
        fi
        sleep 5
    done
fi

# ============================================================
# 完成
# ============================================================
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  离线启动完成！${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "  前端:     ${GREEN}http://localhost:${FRONTEND_PORT}${NC}"
echo -e "  MinIO:    ${GREEN}http://localhost:9001${NC}"
echo -e "  后端 API: ${GREEN}http://localhost:8000${NC}"
echo ""
echo -e "  查看日志:  ${YELLOW}${COMPOSE_CMD} logs -f${NC}"
echo -e "  停止服务:  ${YELLOW}./stop.sh${NC}"
echo ""
echo -e "  ${CYAN}离线模式提示:${NC} 服务运行在隔离网络中"
echo ""

# 容器状态
$COMPOSE_CMD ps 2>/dev/null | grep -v "time=" || true

show_resource_usage
print_failed

release_lock
