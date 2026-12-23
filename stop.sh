#!/bin/bash
# Translator 服务停止脚本
# 职责：只停止本项目 Compose 服务，不清理主机文件、镜像或 volumes。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/scripts/common.sh"
SCRIPT_DIR="${SCRIPT_DIR}"
LOG_DIR="${SCRIPT_DIR}/logs"
cd "$SCRIPT_DIR"

FORCE_STOP=false
GRACE_TIMEOUT=30

usage() {
    echo "用法: $0 [--force] [--timeout N] [--dry-run] [--debug]"
    echo "  --force       使用较短超时停止服务"
    echo "  --timeout N   优雅停止超时，1-120 秒"
    echo "  --dry-run     仅显示将执行的停止命令"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --force) FORCE_STOP=true; shift ;;
        --timeout)
            [[ $# -ge 2 && "$2" =~ ^[0-9]+$ && "$2" -ge 1 && "$2" -le 120 ]] || {
                log_error "--timeout 必须是 1-120 之间的整数"; exit 1;
            }
            GRACE_TIMEOUT="$2"; shift 2 ;;
        --dry-run|--debug) break ;;
        -h|--help) usage; exit 0 ;;
        *) log_error "未知参数: $1"; usage; exit 1 ;;
    esac
done
parse_common_args "$@"

init_log
acquire_lock "stop"
trap release_lock EXIT

detect_docker || exit 1
detect_compose_cmd || exit 1

PROFILE_ARGS=(--profile ollama --profile vllm)
TIMEOUT="$GRACE_TIMEOUT"
if [ "$FORCE_STOP" = true ]; then
    TIMEOUT=10
    log_warn "强制停止模式：优雅停止超时 ${TIMEOUT}s"
fi

log_step "STOP" "停止 Translator Compose 服务"
if [ "$DRY_RUN" = true ]; then
    log_info "[DRY-RUN] $COMPOSE_CMD ${PROFILE_ARGS[*]} down --timeout $TIMEOUT --remove-orphans"
    exit 0
fi

if $COMPOSE_CMD "${PROFILE_ARGS[@]}" down --timeout "$TIMEOUT" --remove-orphans; then
    log_info "Translator 服务已停止"
else
    log_error "Compose 停止失败"
    exit 1
fi

remaining=$(docker ps -q --filter "label=com.docker.compose.project=translator" 2>/dev/null || true)
if [ -n "$remaining" ]; then
    log_error "仍有 Translator 容器运行："
    docker ps --filter "label=com.docker.compose.project=translator" --format '  {{.Names}}  {{.Status}}' || true
    exit 1
fi

log_info "停止验证通过；未清理其他项目的容器、镜像、volume 或 /tmp 文件"
