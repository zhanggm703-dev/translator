#!/bin/bash
# Translator 危险重置脚本
# 职责：仅清理本项目 Compose 资源；与 stop.sh 分离。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/scripts/common.sh"
cd "$SCRIPT_DIR"

if [[ "${1:-}" == "--dry-run" ]]; then
    parse_common_args "$@"
fi

init_log
acquire_lock "reset"
trap release_lock EXIT
detect_docker || exit 1
detect_compose_cmd || exit 1

if [[ "$DRY_RUN" == true ]]; then
    log_warn "[DRY-RUN] 将执行：$COMPOSE_CMD --profile ollama --profile vllm down -v --rmi local --remove-orphans"
    exit 0
fi

echo "此操作只删除 Translator 项目的容器、volume 和本地镜像。"
echo "数据库、翻译记忆、模型缓存和上传文件都可能被删除。"
read -r -p "确认请输入 RESET： " confirm
[[ "$confirm" == "RESET" ]] || { log_info "已取消"; exit 0; }

$COMPOSE_CMD --profile ollama --profile vllm down -v --rmi local --remove-orphans
log_info "Translator 项目资源已重置；未清理其他项目资源或主机 /tmp 文件"
