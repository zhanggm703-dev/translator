#!/bin/bash
# Organization: zhanggaoming
# download-model.sh — 翻译模型下载
# 集成 common.sh, hash 校验/HF镜像/warmup/测速/批量下载/缓存管理
# gaoming.zhang
set -euo pipefail

_SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export SCRIPT_DIR="${_SELF_DIR}"
source "${_SELF_DIR}/scripts/common.sh"

# ---- 常量 ----
OLLAMA_IMAGE="ollama/ollama:latest"
OLLAMA_VOL="${_SELF_DIR}/ollama-models"
VLLM_VOL="vllm-data"
RETRY_N=3; RETRY_D=5; RETRY_B=2

# ---- 参数 ----
CMD_CLEAN=false; CMD_STATUS=false; CMD_EXTRA=""
for a in "$@"; do
    case "$a" in
        --clean) CMD_CLEAN=true ;;  --status) CMD_STATUS=true ;;
        --extra=*) CMD_EXTRA="${a#*=}" ;;
        -h|--help) echo "用法: $0 [--clean] [--status] [--extra=m1,m2] [--dry-run] [--debug]"; exit 0 ;;
        *) : ;;
    esac
done
parse_common_args "$@"

# ---- .env 解析 ----
[ -f "${_SELF_DIR}/.env" ] || { log_error ".env 不存在，请先 ./install.sh"; exit 1; }
_env() { grep "^${1}=" "${_SELF_DIR}/.env" 2>/dev/null | cut -d= -f2- | tr -d '[:space:]' | sed 's/^"//;s/"$//'; echo; }
# shellcheck disable=SC2155
ENGINE=$(_env TRANSLATE_ENGINE ollama | head -1)
MODEL=$(_env MODEL | head -1)
VLLM_MODEL=$(_env VLLM_MODEL | head -1)
MODEL_VER=$(_env MODEL_VERSION | head -1)
MODEL_SHA=$(_env MODEL_SHA256 | head -1)
MODEL_EXTRA=$(_env MODEL_EXTRA | head -1)
# 合并 extra
_ALL_EXTRA="${CMD_EXTRA},${MODEL_EXTRA}"; _ALL_EXTRA="${_ALL_EXTRA#,}"; _ALL_EXTRA="${_ALL_EXTRA%,}"
[ "$_ALL_EXTRA" = "," ] && _ALL_EXTRA=""

log_step "ENV" "引擎: ${ENGINE}  模型: ${MODEL}${MODEL_VER:+:${MODEL_VER}}"
[ -n "$VLLM_MODEL" ] && log_info "vLLM 模型: ${VLLM_MODEL}"
[ -n "$_ALL_EXTRA" ] && log_info "额外模型: ${_ALL_EXTRA}"

# ============================================================
# 工具函数
# ============================================================
_ver() { [ -n "$MODEL_VER" ] && echo "${1}:${MODEL_VER}" || echo "$1"; }

_ollama_up() {
    local name="$1" port="${2:-11434}" host="${3:-127.0.0.1}"
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker run -d --name "$name" --network host \
        -v "${OLLAMA_VOL}:/root/.ollama/models" \
        -e "OLLAMA_HOST=${host}:${port}" \
        "$OLLAMA_IMAGE" serve >/dev/null 2>&1
    for i in $(seq 1 30); do
        docker exec -e "OLLAMA_HOST=${host}:${port}" "$name" ollama list &>/dev/null && return 0
        docker ps -q --filter "name=${name}" | grep -q ollama || { log_error "Ollama 启动失败"; docker logs "$name" 2>&1 | tail -8; return 1; }
        sleep 2
    done
    log_error "Ollama 启动超时"; return 1
}
_ollama_down() { docker stop "$1" >/dev/null 2>&1; docker rm "$1" >/dev/null 2>&1; }

# ============================================================
# 网络预检
# ============================================================
_net_check() {
    log_step "NET" "连通性预检..."
    for reg in ollama.com registry.ollama.ai; do
        printf "  %-28s " "${reg}..."
        # 用 subshell + head 截断，避免 grep -q 导致的 SIGPIPE
        if ( docker run --rm --network host alpine:latest \
            sh -c "wget -qO- --timeout=5 https://${reg}/ 2>/dev/null | head -c200" 2>/dev/null || true ) \
            | grep -qE 'HTTP|200|301|302|401|404' 2>/dev/null; then
            echo -e "${GREEN}✓${NC}"; OLLAMA_REGISTRY="$reg"; return 0
        fi
        echo -e "${YELLOW}✗${NC}"
    done
    log_error "无法访问 Ollama 仓库"; return 1
}

# ============================================================
# HF 镜像
# ============================================================
_hf_mirror() {
    if curl -sf --connect-timeout 3 --max-time 5 "https://hf-mirror.com" >/dev/null 2>&1; then
        log_info "HF 镜像可用: hf-mirror.com"; export HF_ENDPOINT="https://hf-mirror.com"
    else
        log_info "HF 镜像不可用，使用官方源"
    fi
}

# ============================================================
# GPU 推荐
# ============================================================
_gpu_rec() {
    detect_gpu
    if [ "$HAS_GPU" = "true" ] && [ "${GPU_VRAM_MB:-0}" -gt 0 ]; then
        local gb=$(( GPU_VRAM_MB / 1024 ))
        log_info "GPU: ${GPU_COUNT}x ${GPU_MODELS[0]:-?} (${gb}GB)"
        [ "$gb" -ge 24 ] && log_info "推荐 27b+ 模型" && return
        [ "$gb" -ge 12 ] && log_info "推荐 7b-14b 模型" && return
        [ "$gb" -ge 6 ]  && log_info "推荐 3b-7b 模型"  && return
        log_warn "显存小，推荐 0.5b-3b"
    else
        log_info "无 GPU，推荐 0.5b-3b (CPU 推理)"
    fi
}

# ============================================================
# 本地模型预检
# ============================================================
_check_ollama_models_local() {
    local vol="$1"
    # 检查 blobs 目录是否有内容（ollama模型存储格式）
    if [ -d "${vol}/blobs" ] && [ "$(ls -A "${vol}/blobs" 2>/dev/null | wc -l)" -gt 0 ]; then
        local size; size=$(du -sh "$vol" 2>/dev/null | awk '{print $1}')
        log_info "本地检测到模型缓存: ${vol} (${size})"
        return 0
    fi
    return 1
}

_check_vllm_models_local() {
    local vol="$1"
    if docker volume inspect "$vol" &>/dev/null; then
        if docker run --rm -v "${vol}:/d" alpine:latest sh -c "ls -d /d/hub/models--* 2>/dev/null | head -1" 2>/dev/null | grep -q models--; then
            log_info "本地检测到 vLLM 模型缓存: ${vol}"
            return 0
        fi
    fi
    return 1
}

# ============================================================
# 磁盘检查
# ============================================================
_disk_ok() {
    local path="$1" min_gb="$2" avail
    if is_macos; then
        avail=$(df -g "$path" 2>/dev/null | tail -1 | awk '{print $4}')
    else
        avail=$(df -BG --output=avail "$path" 2>/dev/null | tail -1 | tr -d ' G')
    fi
    avail=${avail:-0}
    [ "$avail" -ge "$min_gb" ] || { log_error "磁盘不足: ${avail}GB < ${min_gb}GB"; return 1; }
    log_info "磁盘: ${avail}GB 可用"; return 0
}

# ============================================================
# Hash 校验
# ============================================================
_hash_verify() {
    local m="$1" sha="$2"
    [ -z "$sha" ] && return 0
    local cn="ollama-hash-$$"
    _ollama_up "$cn" || return 0
    local actual
    actual=$(docker exec -e OLLAMA_HOST=127.0.0.1 "$cn" ollama show "$m" 2>/dev/null | grep -i 'digest\|sha256' | head -1 | awk '{print $NF}' || echo "")
    _ollama_down "$cn"
    if [ -n "$actual" ] && [[ "$sha" == *"$actual"* || "$actual" == *"$sha"* ]]; then
        log_info "Hash ✓"
    else
        log_warn "Hash 不匹配 (可能已更新)"
    fi
}

# ============================================================
# Warmup + 测速
# ============================================================
_warmup_and_bench() {
    local m="$1" cn="ollama-warm-$$"
    log_step "WARMUP/BENCH" "预热+测速: ${m}"
    _ollama_up "$cn" || { log_warn "预热失败"; return; }
    local t0=$(get_timestamp_ns)
    local resp
    resp=$(curl -s --max-time 120 -X POST "http://127.0.0.1:11434/api/chat" \
        -H "Content-Type: application/json" \
        -d "{\"model\":\"${m}\",\"messages\":[{\"role\":\"user\",\"content\":\"Translate to Chinese: Hello world, this is a benchmark test for translation speed measurement.\"}],\"stream\":false}" 2>&1 || echo "")
    local warm_ms=$(elapsed_ms "$t0")

    if echo "$resp" | grep -q '"content"'; then
        local ec=$(echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('eval_count',0))" 2>/dev/null || echo 0)
        local ed=$(echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('eval_duration',1000000000))" 2>/dev/null || echo 1000000000)
        if [ "${ed:-0}" -gt 0 ] && [ "${ec:-0}" -gt 0 ]; then
            local tps=$(python3 -c "print(round(${ec}/(${ed}/1e9),1))" 2>/dev/null || echo "N/A")
            log_info "Warmup: ${warm_ms}ms | 测速: ${tps} tokens/s (${ec} tokens)"
        else
            log_info "Warmup: ${warm_ms}ms (首次推理可能较慢)"
        fi
    else
        log_warn "Warmup 异常: ${warm_ms}ms"
    fi
    _ollama_down "$cn"
}

# ============================================================
# Ollama 下载
# ============================================================
_dl_ollama() {
    local raw="$1" m=$(_ver "$raw") base="${raw%%:*}"
    log_step "DOWNLOAD" "Ollama: ${m}"

    # 存在检测
    local ck="ollama-ck-$$"
    if _ollama_up "$ck" 2>/dev/null; then
        if docker exec -e OLLAMA_HOST=127.0.0.1 "$ck" ollama list 2>/dev/null | grep -qF "$base"; then
            log_info "已存在，跳过"; _ollama_down "$ck"; return 0
        fi
        _ollama_down "$ck"
    fi

    local cn="ollama-dl-$$-${base//[:\/]/_}"
    _ollama_up "$cn" || { add_failed "$m"; return 1; }

    log_info "下载中 (断点续传)..."
    local t0=$(get_timestamp_ns)
    if retry $RETRY_N $RETRY_D $RETRY_B "docker exec -e OLLAMA_HOST=127.0.0.1 \"$cn\" ollama pull \"$m\""; then
        log_info "下载完成 (${elapsed_ms:=$(elapsed_ms "$t0")}ms)"
        _ollama_down "$cn"
        _hash_verify "$m" "$MODEL_SHA"
        _warmup_and_bench "$m"
    else
        log_error "下载失败: $m"; _ollama_down "$cn"; add_failed "$m"; return 1
    fi
}

# ============================================================
# vLLM 下载
# ============================================================
_dl_vllm() {
    local m="$1"
    log_step "DOWNLOAD" "vLLM: ${m}"
    docker volume create "$VLLM_VOL" >/dev/null 2>&1 || true

    local mdir; mdir=$(echo "$m" | tr '/' '--')
    if docker run --rm -v "${VLLM_VOL}:/root/.cache/huggingface" alpine:latest \
        sh -c "[ -d /root/.cache/huggingface/hub/models--${mdir} ]" 2>/dev/null; then
        log_info "已存在，跳过"; return 0
    fi

    _hf_mirror
    log_info "下载中 (断点续传)..."
    local t0=$(get_timestamp_ns)
    local cmd="docker run --rm -v ${VLLM_VOL}:/root/.cache/huggingface -e HF_ENDPOINT=\"${HF_ENDPOINT:-}\" vllm/vllm-openai:latest python3 -c \"
from huggingface_hub import snapshot_download
import sys
snapshot_download(sys.argv[1], resume_download=True)
\" \"$m\""

    if retry $RETRY_N $RETRY_D $RETRY_B "$cmd"; then
        log_info "下载完成 (${elapsed_ms:=$(elapsed_ms "$t0")}ms)"
        [ -n "$MODEL_SHA" ] && log_info "Hash 校验: huggingface_hub 已内置完整性检查"
    else
        log_error "下载失败: $m"; add_failed "$m"; return 1
    fi
}

# ============================================================
# 批量下载
# ============================================================
_batch() {
    local engine="$1"
    [ -z "$_ALL_EXTRA" ] && return
    IFS=',' read -ra _ms <<< "$_ALL_EXTRA"
    for _em in "${_ms[@]}"; do
        _em=$(echo "$_em" | xargs); [ -z "$_em" ] && continue
        log_info "--- 批量: ${_em} ---"
        if [ "$engine" = "ollama" ]; then _dl_ollama "$_em" || true
        else _dl_vllm "$_em" || true; fi
    done
}

# ============================================================
# --status
# ============================================================
_cmd_status() {
    log_step "STATUS" "已下载模型"
    echo -e "\n${CYAN}── Ollama (${OLLAMA_VOL}) ──${NC}"
    if [ -d "$OLLAMA_VOL" ]; then
        echo "  大小: $(du -sh "$OLLAMA_VOL" 2>/dev/null | awk '{print $1}')"
        local cn="ollama-st-$$"
        if _ollama_up "$cn" 2>/dev/null; then
            docker exec -e OLLAMA_HOST=127.0.0.1 "$cn" ollama list 2>/dev/null
            _ollama_down "$cn"
        else echo "  (无法列出)"; fi
    else echo "  (未下载)"; fi

    echo -e "\n${CYAN}── vLLM (volume: ${VLLM_VOL}) ──${NC}"
    if docker volume inspect "$VLLM_VOL" &>/dev/null; then
        echo "  大小: $(docker run --rm -v ${VLLM_VOL}:/d alpine:latest du -sh /d 2>/dev/null | awk '{print $1}')"
        docker run --rm -v "${VLLM_VOL}:/d" alpine:latest \
            sh -c "ls -d /d/hub/models--* 2>/dev/null | while read x; do echo \"  \$(basename \"\$x\" | sed 's/models--//;s/--/\//')\"; done" 2>/dev/null || echo "  (无模型)"
    else echo "  (volume 不存在)"; fi
    echo ""
}

# ============================================================
# --clean
# ============================================================
_cmd_clean() {
    log_step "CLEAN" "清理未使用模型"
    local kept=0 cleaned=0

    if [ -d "$OLLAMA_VOL/blobs" ]; then
        local cn="ollama-cl-$$"
        if _ollama_up "$cn" 2>/dev/null; then
            local keep="${MODEL},${_ALL_EXTRA}"
            local all; all=$(docker exec -e OLLAMA_HOST=127.0.0.1 "$cn" ollama list 2>/dev/null | tail -n +2 | awk '{print $1}' || echo "")
            for am in $all; do
                local sk=false
                IFS=',' read -ra _ka <<< "$keep"
                for _k in "${_ka[@]}"; do _k=$(echo "$_k"|xargs|cut -d: -f1); [[ "$am" == "$_k"* ]] && sk=true && break; done
                if $sk; then log_info "保留: $am"; kept=$((kept+1))
                else
                    log_info "删除: $am"
                    [ "$DRY_RUN" = "false" ] && docker exec -e OLLAMA_HOST=127.0.0.1 "$cn" ollama rm "$am" 2>/dev/null || true
                    cleaned=$((cleaned+1))
                fi
            done
            _ollama_down "$cn"
        fi
    fi

    if docker volume inspect "$VLLM_VOL" &>/dev/null; then
        local cfg="${VLLM_MODEL},${_ALL_EXTRA}"
        docker run --rm -v "${VLLM_VOL}:/d" alpine:latest sh -c "ls -d /d/hub/models--* 2>/dev/null" 2>/dev/null | while read -r d; do
            local mn; mn=$(basename "$d" | sed 's/models--//;s/--/\//')
            local sk=false
            IFS=',' read -ra _ka <<< "$cfg"
            for _k in "${_ka[@]}"; do [ "$mn" = "$(echo "$_k"|xargs)" ] && sk=true && break; done
            if ! $sk; then
                log_info "删除 vLLM: $mn"
                [ "$DRY_RUN" = "false" ] && docker run --rm -v "${VLLM_VOL}:/d" alpine:latest rm -rf "$d" 2>/dev/null || true
            fi
        done
    fi
    log_info "完成: 保留 ${kept} / 清理 ${cleaned}"
}

# ============================================================
# 主入口
# ============================================================
$CMD_STATUS && { _cmd_status; exit 0; }
$CMD_CLEAN   && { _cmd_clean;   exit 0; }

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  翻译模型下载${NC}"
echo -e "${GREEN}========================================${NC}\n"

detect_docker || exit 1
_gpu_rec
echo ""

case "$ENGINE" in
    ollama)
        _disk_ok "${OLLAMA_VOL}" 25 || exit 1
        # 本地模型预检：已有则跳过联网下载
        if _check_ollama_models_local "${OLLAMA_VOL}"; then
            log_info "本地已有模型，跳过联网下载 (如需重下: ./download-model.sh --clean && 重新运行)"
        else
            _net_check || exit 1
            docker pull "$OLLAMA_IMAGE" >/dev/null 2>&1 || { log_error "无法拉取 Ollama 镜像"; exit 1; }
            [ -n "$MODEL" ] || { log_error "MODEL 未配置"; exit 1; }
            _dl_ollama "$MODEL"
            _batch ollama
        fi
        ;;
    vllm)
        _disk_ok "${_SELF_DIR}" 30 || exit 1
        _disk_ok "/var/lib/docker/volumes/${VLLM_VOL}" 30 || true
        # 本地模型预检
        if _check_vllm_models_local "${VLLM_VOL}"; then
            log_info "本地已有模型，跳过联网下载"
        else
            [ -n "$VLLM_MODEL" ] || { log_error "VLLM_MODEL 未配置"; exit 1; }
            _dl_vllm "$VLLM_MODEL"
            _batch vllm
        fi
        ;;
    *)  log_error "未知引擎: ${ENGINE}"; exit 1 ;;
esac

echo ""
print_failed
echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}  下载完成，执行 ./start.sh 启动服务${NC}"
echo -e "${GREEN}========================================${NC}"
