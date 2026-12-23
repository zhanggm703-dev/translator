#!/bin/bash
# Organization: zhanggaoming
# ============================================================
# Translator 启动脚本 (v2.0)
# 集成 common.sh，修复兼容性问题，添加增强功能
# ============================================================
set -eo pipefail

# === 确定项目根目录（必须在 source common.sh 之前） ===
SCRIPT_DIR_REAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# === 加载公共库 ===
if [[ -f "${SCRIPT_DIR_REAL}/scripts/common.sh" ]]; then
    source "${SCRIPT_DIR_REAL}/scripts/common.sh"
else
    echo -e "\033[0;31m[ERROR] 未找到 common.sh，请检查项目完整性\033[0m" >&2
    exit 1
fi

# === 修正 common.sh 中的 SCRIPT_DIR（source 时 $0 指向 start.sh） ===
SCRIPT_DIR="$SCRIPT_DIR_REAL"
LOG_DIR="${SCRIPT_DIR}/logs"
cd "$SCRIPT_DIR"

# ============================================================
# 解析参数
# ============================================================
FORCE_REBUILD=false
NO_CACHE_ARG=""
parse_common_args "$@"

# start 默认复用已有镜像；需要重新构建时显式使用 --rebuild 或 --no-cache。
REBUILD_REQUESTED=false
for arg in "$@"; do
    case "$arg" in
        --rebuild|--force-rebuild|--no-cache) REBUILD_REQUESTED=true ;;
    esac
done

if [[ "$FORCE_REBUILD" == "true" ]]; then
    NO_CACHE_ARG="--no-cache"
fi

# ============================================================
# 脚本锁
# ============================================================
acquire_lock "start"

# ============================================================
# 日志初始化
# ============================================================
init_log

# ============================================================
# 错误处理 — 启动失败自动输出日志
# ============================================================
trap_on_error() {
    local exit_code=$?
    if [[ $exit_code -ne 0 ]]; then
        log_error "启动过程中发生错误 (退出码: $exit_code)"
        log_error "━━━━ Docker Compose 最近 50 行日志 ━━━━"
        ${COMPOSE_CMD:-docker compose} logs --tail 50 2>/dev/null || true
        log_error "━━━━ 日志输出结束 ━━━━"
    fi
    release_lock
    exit $exit_code
}
trap trap_on_error ERR
trap 'release_lock' EXIT

# ============================================================
# 显示横幅
# ============================================================
echo ""
echo -e "${GREEN}╔══════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║        Translator 启动脚本 v2.0         ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════╝${NC}"
echo ""

# ============================================================
# 1. Docker 环境检测
# ============================================================
log_step "1/11" "检测 Docker 环境"

detect_docker || {
    log_error "Docker 环境不可用，请先安装 Docker"
    exit 1
}

detect_compose_cmd || exit 1
log_info "Compose 命令: $COMPOSE_CMD"

# === Docker Buildx 检测 ===
BUILDX_AVAILABLE=false
log_info "Docker Buildx: 已禁用，使用传统 docker build"

# ============================================================
# 2. GPU 检测
# ============================================================
log_step "2/11" "检测 GPU 环境"
detect_gpu || true  # 无 GPU 不阻塞

# ============================================================
# 3. 加载配置
# ============================================================
log_step "3/11" "加载配置"

FRONTEND_PORT=80
TRANSLATE_ENGINE="ollama"
MODEL_NAME="translategemma:27b"
VLLM_MODEL="Qwen/Qwen2.5-14B-Instruct"

if [[ -f .env ]]; then
    # 端口
    PORT_FROM_ENV=$(grep -E '^FRONTEND_PORT=' .env | cut -d= -f2- | sed 's/#.*//' | tr -d '[:space:]')
    if [[ "$PORT_FROM_ENV" =~ ^[0-9]+$ ]] && [[ "$PORT_FROM_ENV" -ge 1 ]] && [[ "$PORT_FROM_ENV" -le 65535 ]]; then
        FRONTEND_PORT="$PORT_FROM_ENV"
    fi

    # 引擎
    ENGINE_FROM_ENV=$(grep -E '^TRANSLATE_ENGINE=' .env | cut -d= -f2- | sed 's/#.*//' | tr -d '[:space:]')
    if [[ -n "$ENGINE_FROM_ENV" ]]; then
        TRANSLATE_ENGINE="$ENGINE_FROM_ENV"
    fi

    # Ollama 模型
    MODEL_FROM_ENV=$(grep -E '^MODEL=' .env | cut -d= -f2- | tr -d '[:space:]')
    [[ -n "$MODEL_FROM_ENV" ]] && MODEL_NAME="$MODEL_FROM_ENV"

    # vLLM 模型
    VLLM_MODEL_FROM_ENV=$(grep -E '^VLLM_MODEL=' .env | cut -d= -f2- | tr -d '[:space:]')
    [[ -n "$VLLM_MODEL_FROM_ENV" ]] && VLLM_MODEL="$VLLM_MODEL_FROM_ENV"
fi

log_info "翻译引擎: $TRANSLATE_ENGINE"
log_info "前端端口: $FRONTEND_PORT"
log_info "Ollama 模型: $MODEL_NAME"
log_info "vLLM 模型: $VLLM_MODEL"

# ============================================================
# 4. 磁盘空间检查
# ============================================================
log_step "4/11" "磁盘空间检查"
check_disk "." 5 || {
    log_error "磁盘空间不足，退出"
    exit 1
}

# ============================================================
# 5. PyPI 镜像测速
# ============================================================
log_step "5/11" "PyPI 镜像测速"
if [[ "$REBUILD_REQUESTED" == "true" ]]; then
    detect_best_pypi_mirror || true
else
    log_info "启动模式跳过 PyPI 镜像测速"
    PIP_INDEX_URL=""
fi

# ============================================================
# 6. 代理检测 (HTTP + SOCKS5)
# ============================================================
log_step "6/11" "检测代理"
if [[ "$REBUILD_REQUESTED" == "true" ]]; then
    detect_proxy || true
else
    log_info "启动模式跳过代理检测"
fi

# ============================================================
# 7. 缓存清理检测（版本升级时自动清理脏缓存）
# ============================================================
log_step "7/11" "缓存清理检测"

CACHE_VERSION="v3"  # 修改此版本号可强制触发下次清理
CACHE_VERSION_FILE="${SCRIPT_DIR}/.cache_version"

if [[ -f "$CACHE_VERSION_FILE" ]] && [[ "$(cat $CACHE_VERSION_FILE)" == "$CACHE_VERSION" ]]; then
    log_info "缓存版本 $CACHE_VERSION 已是最新，无需清理"
else
    log_warn "检测到版本变更（或首次部署），将自动清理翻译缓存和脏记忆"
    export CLEAR_CACHE_ON_START=true
fi

# ============================================================
# 8. 停止旧容器
# ============================================================
log_step "8/11" "停止旧容器"

# 根据翻译引擎选择 profile
case "$TRANSLATE_ENGINE" in
    ollama) PROFILE_ARG="--profile ollama" ;;
    vllm)   PROFILE_ARG="--profile vllm" ;;
    *)      PROFILE_ARG="" ;;
esac

log_info "Profile: ${PROFILE_ARG:-默认(无)}"

if [[ "$DRY_RUN" == "true" ]]; then
    log_info "[DRY-RUN] 将执行: $COMPOSE_CMD $PROFILE_ARG down --remove-orphans"
else
    $COMPOSE_CMD $PROFILE_ARG down --remove-orphans 2>/dev/null || true
    log_info "旧容器已清理(含孤儿容器)"
fi

# ============================================================
# 9. 端口检查
# ============================================================
log_step "9/11" "端口占用检查"

if [[ "$DRY_RUN" == "false" ]]; then
    # 只告警，不自动杀死主机上的其他进程；项目自身容器由 Compose 负责管理。
    check_port "$FRONTEND_PORT" || log_warn "端口 $FRONTEND_PORT 已被占用，请确认是否为本项目"
    log_info "端口检查完成（未自动结束外部进程）"
fi

# ============================================================
# 9. 构建镜像
# ============================================================
log_step "10/11" "构建镜像"

if [[ "$DRY_RUN" == "true" ]]; then
    log_info "[DRY-RUN] 将构建镜像"
else
    # 网络模式选择（代理可用时使用 host 网络）
    if [[ -n "$PROXY_PORT" ]]; then
        NETWORK_MODE="--network host"
        log_info "使用 host 网络模式 (代理: ${PROXY_HOST}:${PROXY_PORT})"
    else
        NETWORK_MODE=""
        log_info "使用默认网络模式 (直连)"
    fi

    # 默认启动已有镜像；显式 --rebuild/--no-cache 时才重新构建。
    BACKEND_IMAGE_EXISTS=false
    if docker image inspect translatorv1-backend:latest &>/dev/null; then
        BACKEND_IMAGE_EXISTS=true
    fi

    if [[ "$REBUILD_REQUESTED" == "true" ]] || [[ "$BACKEND_IMAGE_EXISTS" == "false" ]]; then
        [[ "$REBUILD_REQUESTED" == "true" ]] && log_info "执行镜像重建" || log_info "后端镜像不存在，执行首次构建"
        # 构建 backend 镜像
        if [[ "$BUILDX_AVAILABLE" == "true" ]]; then
            log_info "使用 Docker Buildx 构建 backend"
            # buildx 不继承 registry-mirrors，先预拉基础镜像
            log_info "预拉取基础镜像 python:3.11-slim..."
            docker pull python:3.11-slim 2>/dev/null || true
            docker buildx build $NETWORK_MODE \
                --build-arg PIP_INDEX_URL="${PIP_INDEX_URL}" \
                $NO_CACHE_ARG \
                -t translatorv1-backend \
                --load \
                ./backend
        else
            docker build $NETWORK_MODE \
                --build-arg PIP_INDEX_URL="${PIP_INDEX_URL}" \
                $NO_CACHE_ARG \
                -t translatorv1-backend \
                ./backend
        fi
        # 构建前端镜像
        log_info "构建前端镜像..."
        $COMPOSE_CMD build \
            --build-arg PIP_INDEX_URL="${PIP_INDEX_URL}" \
            $NO_CACHE_ARG \
            frontend
        log_info "镜像构建完成"
    else
        log_info "复用已有镜像，跳过构建（如需重建请使用 ./start.sh --rebuild）"
    fi
fi

# ============================================================
# 10. 启动服务
# ============================================================
log_step "11/11" "启动服务"

if [[ "$DRY_RUN" == "true" ]]; then
    log_info "[DRY-RUN] 将执行: $COMPOSE_CMD $PROFILE_ARG up -d --remove-orphans"
else
    $COMPOSE_CMD $PROFILE_ARG up -d --remove-orphans
    log_info "服务已启动 (detached mode)"
fi

echo ""

# ============================================================
# 11. 基础设施健康检查 (Redis, MinIO)
# ============================================================
log_step "INFRA" "基础服务健康检查"

if [[ "$DRY_RUN" == "false" ]]; then
    log_info "等待 Redis 就绪..."
    wait_for_container "translatorv1-redis-1" 60 || {
        log_warn "Redis 就绪检测超时，继续..."
    }

    log_info "等待 MinIO 就绪..."
    wait_for_container "translatorv1-minio-1" 60 || {
        log_warn "MinIO 就绪检测超时，继续..."
    }
fi

# ============================================================
# 12. 后端 API 健康检查
# ============================================================
log_step "API" "后端 API 健康检查"

if [[ "$DRY_RUN" == "false" ]]; then
    wait_for_health "http://localhost:${FRONTEND_PORT}/api/health" "后端 API" 90 || {
        log_error "后端 API 健康检查失败"
        add_failed "后端 API 未就绪"
    }

    # 前端健康检查
    wait_for_health "http://localhost:${FRONTEND_PORT}" "前端" 30 || {
        log_warn "前端健康检查失败（可能正在构建中）"
    }
fi

# ============================================================
# 13. 模型引擎就绪检测
# ============================================================
log_step "MODEL" "模型引擎就绪检测"

if [[ "$DRY_RUN" == "false" ]]; then
    if [[ "$TRANSLATE_ENGINE" == "ollama" ]]; then
        log_info "等待 Ollama 容器..."
        wait_for_container "translatorv1-ollama-1" 120 || {
            log_error "Ollama 容器未就绪"
            add_failed "Ollama 容器"
        }

        # 使用 ollama list 确认模型真实加载
        if docker ps --format '{{.Names}}' | grep -q 'ollama'; then
            ollama_container=$(docker ps --format '{{.Names}}' | grep 'ollama' | head -1)
            log_info "检查 Ollama 模型: $MODEL_NAME"

            # 等待 ollama API 就绪
            for i in $(seq 1 30); do
                if docker exec "$ollama_container" ollama list &>/dev/null; then
                    break
                fi
                sleep 2
            done

            if docker exec "$ollama_container" ollama list 2>/dev/null | grep -q "$MODEL_NAME"; then
                log_info "Ollama 模型 $MODEL_NAME 已加载"
            else
                log_warn "Ollama 模型 $MODEL_NAME 未下载"
                log_warn "请执行: ./download-model.sh"
                log_warn "或在容器内: docker exec -it $ollama_container ollama pull $MODEL_NAME"
                add_failed "Ollama 模型 $MODEL_NAME 未下载"
            fi
        fi

        # GPU 提示
        if [[ "$HAS_GPU" == "true" ]]; then
            log_warn "检测到 NVIDIA GPU，如需更高性能可改用 vLLM:"
            log_warn "  编辑 .env 文件，将 TRANSLATE_ENGINE 改为 vllm"
        fi

    elif [[ "$TRANSLATE_ENGINE" == "vllm" ]]; then
        log_info "等待 vLLM 容器..."
        wait_for_container "translatorv1-vllm-1" 300 || {
            log_error "vLLM 容器未就绪"
            add_failed "vLLM 容器"
        }

        # 通过 /v1/models 确认模型真实加载
        log_info "检查 vLLM 模型加载状态..."
        vllm_ready=false
        for i in $(seq 1 60); do
            model_count=$(curl -sf http://localhost:8000/v1/models 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d.get('data',[])))" 2>/dev/null || echo "0")
            if [[ "${model_count:-0}" -gt 0 ]]; then
                log_info "vLLM 已加载 ${model_count} 个模型"
                curl -sf http://localhost:8000/v1/models 2>/dev/null | python3 -c "
import sys, json
data = json.load(sys.stdin).get('data',[])
for m in data:
    print(f'  - {m.get(\"id\",\"?\")}')" 2>/dev/null || true
                vllm_ready=true
                break
            fi
            sleep 5
        done

        if [[ "$vllm_ready" == "false" ]]; then
            log_warn "vLLM 模型加载中或超时（首次启动可能需要较长时间下载模型）"
            add_failed "vLLM 模型未确认加载"
        fi

        # 检查模型是否已下载到 volume
        model_dir_encoded=$(echo "$VLLM_MODEL" | tr '/' '--')
        if docker run --rm \
            -v vllm-data:/root/.cache/huggingface \
            alpine:latest \
            sh -c "[ -d /root/.cache/huggingface/hub/models--${model_dir_encoded} ]" 2>/dev/null; then
            log_info "vLLM 模型 $VLLM_MODEL 已缓存"
        else
            log_warn "vLLM 模型 $VLLM_MODEL 未缓存，首次启动将自动下载"
        fi
    fi
fi

# ============================================================
# 14. 健康检查完整链路 (frontend → backend → model)
# ============================================================
log_step "CHAIN" "完整链路健康检查"

if [[ "$DRY_RUN" == "false" ]]; then
    # 前端 → 后端
    frontend_check_url="http://localhost:${FRONTEND_PORT}"
    if curl -sf --max-time 5 "$frontend_check_url" >/dev/null 2>&1; then
        log_info "前端 → 后端: OK"
    else
        log_warn "前端 → 后端: 链接异常"
        add_failed "前端→后端链路"
    fi

    # 后端 → 模型引擎
    if [[ "$TRANSLATE_ENGINE" == "ollama" ]]; then
        if curl -sf --max-time 5 "http://localhost:11434/api/tags" >/dev/null 2>&1; then
            log_info "后端 → Ollama: OK"
        else
            log_warn "后端 → Ollama: 链接异常"
            add_failed "后端→Ollama链路"
        fi
    elif [[ "$TRANSLATE_ENGINE" == "vllm" ]]; then
        if curl -sf --max-time 5 "http://localhost:8000/health" >/dev/null 2>&1; then
            log_info "后端 → vLLM: OK"
        else
            log_warn "后端 → vLLM: 链接异常"
            add_failed "后端→vLLM链路"
        fi
    fi
fi

# ============================================================
# 15. 容器自动恢复检查
# ============================================================
if [[ "$DRY_RUN" == "false" ]]; then
    log_info "容器重启策略: restart=always (已配置自动恢复)"
    # 验证关键容器运行状态
    unhealthy=$(docker ps --filter "health=unhealthy" --format '{{.Names}}' 2>/dev/null || true)
    if [[ -n "$unhealthy" ]]; then
        log_warn "以下容器健康检查异常:"
        echo "$unhealthy" | while read -r c; do
            [[ -n "$c" ]] && log_warn "  - $c"
        done
    else
        log_info "所有容器健康状态正常"
    fi
fi

# ============================================================
# 16. 资源监控
# ============================================================
show_resource_usage

# ============================================================
# 17. 容器状态
# ============================================================
echo -e "${CYAN}━━━━ 容器状态 ━━━━${NC}"
$COMPOSE_CMD ps 2>/dev/null | grep -v "time=" || true

# ============================================================
# 18. 失败项汇总
# ============================================================
print_failed

# ============================================================
# 19. 写入缓存版本标记（清理成功后记录，避免下次重复清理）
# ============================================================
if [[ "$CLEAR_CACHE_ON_START" == "true" ]] && [[ ${#FAILED_ITEMS[@]} -eq 0 ]]; then
    log_info "缓存清理已完成，写入版本标记 $CACHE_VERSION"
    echo "$CACHE_VERSION" > "$CACHE_VERSION_FILE"
elif [[ "$CLEAR_CACHE_ON_START" == "true" ]]; then
    log_warn "检测到失败项，不写入缓存版本标记；下次启动将重试清理"
fi

# ============================================================
# 20. 启动摘要
# ============================================================
echo ""
echo -e "${GREEN}╔══════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║       Translator 启动完成！             ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════╝${NC}"
echo ""
echo -e "  前端:     ${GREEN}http://localhost:${FRONTEND_PORT}${NC}"
echo -e "  MinIO:    ${GREEN}http://localhost:9001${NC}"
echo -e "  后端 API: ${GREEN}http://localhost:8000${NC}"
echo -e "  引擎:     ${GREEN}${TRANSLATE_ENGINE}${NC}"
echo ""
echo -e "  查看日志:  ${YELLOW}$COMPOSE_CMD logs -f${NC}"
echo -e "  停止服务:  ${YELLOW}./stop.sh${NC}"
if [[ -n "$LOG_FILE" ]]; then
    echo -e "  本次日志:  ${YELLOW}${LOG_FILE}${NC}"
fi
echo ""

# 如果存在失败项，以非零退出
if [[ ${#FAILED_ITEMS[@]} -gt 0 ]]; then
    exit 1
fi

exit 0
