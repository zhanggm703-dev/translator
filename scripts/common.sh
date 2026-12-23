#!/bin/bash
# Organization: zhanggaoming
# ============================================================
# common.sh — Translator 公共函数库
# 所有脚本统一引用: source "$(dirname "$0")/scripts/common.sh"
# ============================================================

# === 颜色 ===
declare -r RED='\033[0;31m'
declare -r GREEN='\033[0;32m'
declare -r YELLOW='\033[0;33m'
declare -r BLUE='\033[0;34m'
declare -r CYAN='\033[0;36m'
declare -r MAGENTA='\033[0;35m'
declare -r NC='\033[0m'

# === 全局状态 ===
# 使用 BASH_SOURCE[0] 获取 common.sh 自身路径 (无论从哪个目录 source)
declare -g SCRIPT_NAME="${0##*/}"
declare -g _COMMON_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
declare -g SCRIPT_DIR="$(cd "${_COMMON_DIR}/.." && pwd)"
declare -g LOG_DIR="${SCRIPT_DIR}/logs"
declare -g TIMESTAMP=$(date +%Y%m%d_%H%M%S)
declare -g LOCK_FILE=""
declare -g DRY_RUN=false
declare -g DEBUG=false
declare -g FAILED_ITEMS=()

# ============================================================
# 工具函数
# ============================================================

command_exists() { command -v "$1" >/dev/null 2>&1; }

# 判断是否为 macOS (shellcheck 兼容: date +%s%N 不可用)
is_macos() { [[ "$(uname -s)" == "Darwin" ]]; }

# 高精度时间戳 (纳秒)
get_timestamp_ns() {
    if is_macos; then
        # macOS 不支持 %N
        python3 -c 'import time; print(int(time.time() * 1e9))' 2>/dev/null || echo "$(date +%s)000000000"
    else
        date +%s%N 2>/dev/null || echo "$(date +%s)000000000"
    fi
}

# 高精度耗时计算 (ms)
elapsed_ms() {
    local start_ns=$1
    local end_ns=$(get_timestamp_ns)
    echo $(( (end_ns - start_ns) / 1000000 ))
}

# ============================================================
# 日志系统
# ============================================================

init_log() {
    if ! mkdir -p "$LOG_DIR" 2>/dev/null || [ ! -w "$LOG_DIR" ]; then
        LOG_DIR="${TMPDIR:-/tmp}/translatorv1-logs"
        mkdir -p "$LOG_DIR"
        log_warn "项目日志目录不可写，改用: $LOG_DIR"
    fi
    LOG_FILE="$LOG_DIR/${SCRIPT_NAME%.sh}_${TIMESTAMP}.log"
    exec 3>&1 4>&2
    exec 1> >(tee -a "$LOG_FILE") 2>&1
    echo "======== $(date) | $SCRIPT_NAME 开始 ========" >> "$LOG_FILE"
}

log_info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step()  { echo -e "${BLUE}[$1]${NC} $2"; }

# ============================================================
# 脚本锁 — 防止重复启动
# ============================================================

acquire_lock() {
    local name="${1:-$SCRIPT_NAME}"
    LOCK_FILE="/tmp/translator_${name%.sh}.lock"
    if [ -f "$LOCK_FILE" ]; then
        local pid=$(cat "$LOCK_FILE" 2>/dev/null)
        if kill -0 "$pid" 2>/dev/null; then
            log_error "$SCRIPT_NAME 已在运行 (PID: $pid)，退出"
            exit 1
        fi
        log_warn "清理残留锁文件 (PID: $pid 不存在)"
        rm -f "$LOCK_FILE"
    fi
    echo $$ > "$LOCK_FILE"
}

release_lock() {
    [ -n "$LOCK_FILE" ] && rm -f "$LOCK_FILE"
}

# ============================================================
# 重试包装器
# ============================================================

retry() {
    local max_attempts="${1:-3}"
    local delay="${2:-5}"
    local backoff="${3:-2}"
    shift 3
    local cmd="$*"
    local attempt=1
    local current_delay=$delay

    while [ $attempt -le $max_attempts ]; do
        if eval "$cmd"; then
            return 0
        fi
        if [ $attempt -lt $max_attempts ]; then
            log_warn "重试 $attempt/$max_attempts 失败，${current_delay}s 后重试..."
            sleep "$current_delay"
            current_delay=$(( current_delay * backoff ))
        fi
        attempt=$(( attempt + 1 ))
    done
    log_error "重试 $max_attempts 次后仍然失败: $cmd"
    return 1
}

# ============================================================
# Hash 校验 (SHA256)
# ============================================================

verify_sha256() {
    local file=$1
    local expected=$2
    if [ ! -f "$file" ]; then
        log_error "Hash 校验: 文件不存在: $file"
        return 1
    fi
    local actual
    actual=$(sha256sum "$file" 2>/dev/null | awk '{print $1}' || shasum -a 256 "$file" 2>/dev/null | awk '{print $1}')
    if [ "$actual" = "$expected" ]; then
        return 0
    else
        log_error "Hash 校验失败: $file"
        log_error "  期望: $expected"
        log_error "  实际: $actual"
        return 1
    fi
}

# ============================================================
# 进度显示
# ============================================================

show_progress() {
    local current=$1
    local total=$2
    local desc="${3:-}"
    local pct=$(( current * 100 / total ))
    local bar_len=30
    local filled=$(( pct * bar_len / 100 ))
    local empty=$(( bar_len - filled ))
    printf "\r${CYAN}[%-${bar_len}s]${NC} %3d%% %s" \
        "$(printf '#%.0s' $(seq 1 $filled))" "$pct" "$desc"
    [ "$current" -eq "$total" ] && echo ""
}

# ============================================================
# OS 检测
# ============================================================

detect_os() {
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        OS_ID="${ID}"
        OS_VERSION="${VERSION_ID}"
        OS_NAME="${NAME}"
    elif is_macos; then
        OS_ID="macos"
        OS_VERSION=$(sw_vers -productVersion 2>/dev/null || echo "unknown")
        OS_NAME="macOS"
    else
        log_error "无法检测操作系统类型"
        return 1
    fi

    case "$OS_ID" in
        ubuntu|debian)
            PKG_MANAGER="apt"
            PKG_UPDATE="apt update"
            PKG_INSTALL="apt install -y"
            ;;
        centos|rhel|fedora|rocky|almalinux)
            if command_exists dnf; then
                PKG_MANAGER="dnf"
                PKG_UPDATE="dnf makecache"
                PKG_INSTALL="dnf install -y"
            else
                PKG_MANAGER="yum"
                PKG_UPDATE="yum makecache"
                PKG_INSTALL="yum install -y"
            fi
            ;;
        macos)
            PKG_MANAGER="brew"
            PKG_UPDATE="brew update"
            PKG_INSTALL="brew install"
            ;;
        *)
            log_error "不支持的操作系统: $OS_NAME"
            return 1
            ;;
    esac

    log_info "系统: $OS_NAME ($OS_ID $OS_VERSION)"
    log_info "包管理器: $PKG_MANAGER"
    return 0
}

# ============================================================
# GPU 检测
# ============================================================

detect_gpu() {
    HAS_GPU=false
    GPU_COUNT=0
    GPU_VRAM_MB=0
    GPU_MODELS=()

    if command_exists nvidia-smi && nvidia-smi &>/dev/null; then
        GPU_COUNT=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | wc -l)
        if [ "$GPU_COUNT" -gt 0 ]; then
            HAS_GPU=true
            GPU_VRAM_MB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ')
            mapfile -t GPU_MODELS < <(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null)
            log_info "GPU: ${GPU_COUNT}x ${GPU_MODELS[0]}, 显存 ${GPU_VRAM_MB} MiB"
            return 0
        fi
    fi

    # lspci 兜底
    if command_exists lspci; then
        local gpu_info
        gpu_info=$(lspci | grep -i 'vga\|3d\|display' | grep -i 'nvidia\|amd\|intel' 2>/dev/null || true)
        if [ -n "$gpu_info" ]; then
            HAS_GPU=true
            GPU_COUNT=$(echo "$gpu_info" | wc -l)
            GPU_VRAM_MB=0
            log_warn "检测到 GPU 设备但驱动未就绪"
            return 0
        fi
    fi

    log_info "GPU: 未检测到"
    return 1
}

# ============================================================
# 磁盘空间检查
# ============================================================

check_disk() {
    local path="${1:-.}"
    local min_gb="${2:-5}"
    local available
    # 兼容 macOS
    if is_macos; then
        available=$(df -g "$path" 2>/dev/null | tail -1 | awk '{print $4}')
    else
        available=$(df -BG --output=avail "$path" 2>/dev/null | tail -1 | tr -d ' G') || available=0
    fi
    if [ "${available:-0}" -lt "$min_gb" ]; then
        log_error "磁盘空间不足: 可用 ${available}GB，需要 ${min_gb}GB"
        return 1
    fi
    log_info "磁盘空间: ${available}GB 可用 (需要 ${min_gb}GB)"
    return 0
}

# ============================================================
# 代理检测 (HTTP + SOCKS5)
# ============================================================

detect_proxy() {
    PROXY_HOST=""
    PROXY_PORT=""
    PROXY_TYPE=""

    # 先检查环境变量
    for var in https_proxy HTTPS_PROXY http_proxy HTTP_PROXY all_proxy ALL_PROXY; do
        local val="${!var}"
        if [ -n "$val" ]; then
            log_info "代理: 环境变量 $var=$val"
            PROXY_HOST="$val"
            return 0
        fi
    done

    # 检测常用代理端口
    local proxies=(
        "7890:http"
        "7891:http"
        "1080:socks5"
        "10809:http"
        "8118:http"
        "8888:http"
        "3128:http"
    )
    for entry in "${proxies[@]}"; do
        local port="${entry%%:*}"
        local ptype="${entry##*:}"
        if curl -sf --max-time 2 --connect-timeout 1 "http://127.0.0.1:$port" >/dev/null 2>&1; then
            PROXY_HOST="127.0.0.1"
            PROXY_PORT="$port"
            PROXY_TYPE="$ptype"
            log_info "代理: $PROXY_TYPE://${PROXY_HOST}:${PROXY_PORT}"
            return 0
        fi
    done

    log_info "代理: 未检测到"
    return 1
}

# ============================================================
# PyPI 镜像测速
# ============================================================

detect_best_pypi_mirror() {
    local mirrors=(
        "https://mirror.sjtu.edu.cn/pypi/simple/"
        "https://mirrors.sjtug.sjtu.edu.cn/pypi/simple/"
        "https://pypi.doubanio.com/simple/"
        "https://mirrors.aliyun.com/pypi/simple/"
        "https://pypi.mirrors.ustc.edu.cn/simple/"
        "https://mirrors.cloud.tencent.com/pypi/simple/"
        "https://pypi.org/simple/"
    )

    local best_mirror="${mirrors[0]}"
    local best_time=99999

    log_info "PyPI 镜像测速..."
    for mirror in "${mirrors[@]}"; do
        local start_ns=$(get_timestamp_ns)
        if curl -sf --max-time 3 --connect-timeout 2 "$mirror" >/dev/null 2>&1; then
            local elapsed=$(elapsed_ms "$start_ns")
            echo -e "  ${GREEN}✓${NC} $mirror (${elapsed}ms)"
            if [ "$elapsed" -lt "$best_time" ]; then
                best_time=$elapsed
                best_mirror=$mirror
            fi
        else
            echo -e "  ${RED}✗${NC} $mirror (超时)"
        fi
    done

    if [[ "$best_time" -ge 99999 ]]; then
        log_warn "所有 PyPI 镜像均不可达，将使用默认源（可能失败）"
        PIP_INDEX_URL=""
        export PIP_INDEX_URL
        return 1
    fi

    log_info "最快 PyPI 源: $best_mirror (${best_time}ms)"
    PIP_INDEX_URL="$best_mirror"
    export PIP_INDEX_URL
}

# ============================================================
# Docker 检测
# ============================================================

detect_docker() {
    if ! command_exists docker; then
        log_error "Docker 未安装"
        return 1
    fi
    if ! docker info &>/dev/null; then
        log_error "Docker daemon 未运行或无权限"
        return 1
    fi
    log_info "Docker: $(docker --version)"
    return 0
}

detect_compose_cmd() {
    if docker compose version &>/dev/null; then
        COMPOSE_CMD="docker compose"
    elif command_exists docker-compose && docker-compose version &>/dev/null; then
        COMPOSE_CMD="docker-compose"
    else
        log_error "未找到 Docker Compose，请先运行 ./install.sh"
        return 1
    fi
    log_info "Compose: $COMPOSE_CMD"
    return 0
}

# ============================================================
# 端口冲突检测
# ============================================================

check_port() {
    local port=$1
    local pid
    if command_exists ss; then
        pid=$(ss -tlnp "sport = :$port" 2>/dev/null | grep -oP '(?:pid=|\",pid=)\K[0-9]+' | head -1)
    elif command_exists lsof; then
        pid=$(lsof -ti:"$port" 2>/dev/null | head -1)
    fi
    if [ -n "$pid" ]; then
        local cmd
        cmd=$(ps -p "$pid" -o comm= 2>/dev/null || echo "unknown")
        log_warn "端口 $port 被占用: PID=$pid ($cmd)"
        return 1
    fi
    return 0
}

safe_kill_port() {
    local port=$1
    local pid
    if command_exists ss; then
        pid=$(ss -tlnp "sport = :$port" 2>/dev/null | grep -oP '(?:pid=|\",pid=)\K[0-9]+' | head -1)
    elif command_exists lsof; then
        pid=$(lsof -ti:"$port" 2>/dev/null | head -1)
    fi
    [ -z "$pid" ] && return 0

    local cmd
    cmd=$(ps -p "$pid" -o comm= 2>/dev/null || echo "")
    if [[ "$cmd" == *"docker"* || "$cmd" == *"containerd"* ]]; then
        log_warn "端口 $port 被 Docker 占用，跳过清理"
        return 0
    fi
    log_warn "释放端口 $port (PID: $pid, $cmd)"
    kill "$pid" 2>/dev/null || true
    sleep 2
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
}

# ============================================================
# 服务健康检查 (通用)
# ============================================================

wait_for_health() {
    local url=$1
    local name=$2
    local max_wait="${3:-60}"
    local expected_code="${4:-200}"

    log_info "等待 $name 就绪 (最长 ${max_wait}s)..."
    local elapsed=0
    local last_status=""
    while [ $elapsed -lt $max_wait ]; do
        local http_code
        http_code=$(curl -s -o /dev/null -w "%{http_code}" "$url" 2>/dev/null || echo "000")
        if [ "$http_code" = "$expected_code" ]; then
            log_info "$name 已就绪 (${elapsed}s)"
            return 0
        fi
        if [ "$http_code" != "$last_status" ]; then
            log_info "  $name: HTTP $http_code (${elapsed}s)"
            last_status="$http_code"
        fi
        sleep 3
        elapsed=$((elapsed + 3))
    done
    log_error "$name 启动超时 (${elapsed}s)"
    return 1
}

# ============================================================
# Docker 容器健康检查
# ============================================================

wait_for_container() {
    local container_name=$1
    local max_wait="${2:-60}"
    log_info "等待容器 $container_name 运行..."
    local elapsed=0
    while [ $elapsed -lt $max_wait ]; do
        if docker ps --format '{{.Names}}' | grep -q "^${container_name}$"; then
            local status
            status=$(docker inspect -f '{{.State.Health.Status}}' "$container_name" 2>/dev/null || echo "no-healthcheck")
            if [ "$status" = "healthy" ] || [ "$status" = "no-healthcheck" ]; then
                log_info "容器 $container_name 运行中"
                return 0
            fi
        fi
        sleep 3
        elapsed=$((elapsed + 3))
    done
    log_error "容器 $container_name 启动超时"
    return 1
}

# ============================================================
# Python / pip 版本检测
# ============================================================

check_python() {
    local min_version="${1:-3.10}"
    if ! command_exists python3; then
        log_error "Python3 未安装"
        return 1
    fi
    local py_ver
    py_ver=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
    log_info "Python: $py_ver"
    if [ "$(printf '%s\n' "$min_version" "$py_ver" | sort -V | head -1)" != "$min_version" ]; then
        log_error "Python 版本过低: $py_ver (需要 >= $min_version)"
        return 1
    fi
    return 0
}

check_pip() {
    local min_version="${1:-22.0}"
    if ! python3 -m pip --version &>/dev/null; then
        log_error "pip 未安装"
        return 1
    fi
    local pip_ver
    pip_ver=$(python3 -m pip --version | awk '{print $2}')
    log_info "pip: $pip_ver"
    # 版本比对
    if [ "$(printf '%s\n' "$min_version" "$pip_ver" | sort -V | head -1)" != "$min_version" ]; then
        log_error "pip 版本过低: $pip_ver (需要 >= $min_version)"
        return 1
    fi
    return 0
}

# ============================================================
# pip 自动安装 (ensurepip → 系统包管理器)
# ============================================================

install_pip() {
    log_info "尝试安装 pip..."

    # 1. ensurepip (内置，无需网络)
    if python3 -m ensurepip --upgrade 2>/dev/null; then
        python3 -m pip install --upgrade pip 2>/dev/null || true
        python3 -m pip --version &>/dev/null && return 0
    fi

    # 2. 离线模式检查
    if [ "${OFFLINE_MODE:-false}" = true ]; then
        log_error "离线模式: 无法安装 pip"
        return 1
    fi

    # 3. 系统包管理器
    case "${PKG_MANAGER:-apt}" in
        apt)
            sudo apt update -qq 2>/dev/null || true
            sudo apt install -y python3-pip python3-venv 2>/dev/null || return 1
            ;;
        dnf|yum)
            sudo $PKG_MANAGER install -y python3-pip 2>/dev/null || return 1
            ;;
        brew)
            log_warn "请手动安装: brew install python3"
            return 1
            ;;
        *)
            log_error "无法自动安装 pip，请手动安装 python3-pip"
            return 1
            ;;
    esac

    python3 -m pip --version &>/dev/null || return 1
    log_info "pip 安装完成"
    return 0
}

# ============================================================
# 源码完整性检查 — 防止空骨架文件被构建
# ============================================================

check_source_integrity() {
    local all_ok=true

    for entry in "$@"; do
        local file="${entry%%:*}"
        local min="${entry##*:}"
        local actual=0
        local fpath="${SCRIPT_DIR}/backend/${file}"

        if [ -f "$fpath" ]; then
            actual=$(wc -l < "$fpath" 2>/dev/null || echo 0)
        fi

        if [ "$actual" -lt "$min" ]; then
            log_error "  backend/${file}: ${actual} 行 (需要 >= ${min}) — 疑似空骨架"
            all_ok=false
        else
            log_info "  backend/${file}: ${actual} 行 ✓"
        fi
    done

    if [ "$all_ok" = false ]; then
        log_error "部分核心文件代码不完整，请检查源码是否完整迁移"
        return 1
    fi
    return 0
}

# ============================================================
# 原子写入
# ============================================================

atomic_write() {
    local file=$1
    local content=$2
    local tmp="${file}.tmp.$$"
    echo "$content" > "$tmp" && mv "$tmp" "$file"
}

# ============================================================
# 参数解析 (debug / dry-run)
# ============================================================

parse_common_args() {
    for arg in "$@"; do
        case "$arg" in
            --dry-run) DRY_RUN=true; log_info "DRY-RUN 模式: 不会执行实际操作" ;;
            --debug)   DEBUG=true; set -x; log_info "DEBUG 模式已启用" ;;
            --no-cache) FORCE_REBUILD=true; log_info "强制重建(--no-cache)" ;;
            -h|--help)
                echo "用法: $SCRIPT_NAME [--dry-run] [--debug] [--no-cache]"
                exit 0
                ;;
        esac
    done
}

# ============================================================
# 资源监控
# ============================================================

show_resource_usage() {
    echo ""
    echo -e "${CYAN}━━━━ 资源占用 ━━━━${NC}"
    echo -e "  CPU:  $(top -bn1 | grep 'Cpu(s)' | awk '{print $2}' | cut -d'%' -f1 2>/dev/null || echo 'N/A')%"
    echo -e "  MEM:  $(free -h | awk '/^Mem:/ {print $3 "/" $2}' 2>/dev/null || echo 'N/A')"
    if command_exists nvidia-smi && nvidia-smi &>/dev/null; then
        echo -e "  GPU:  $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | awk '{printf "%d/%d MiB", $1, $2}' || echo 'N/A')"
    fi
    echo -e "  DISK: $(df -h "${SCRIPT_DIR}" | tail -1 | awk '{print $3 "/" $2 " (" $5 ")"}' 2>/dev/null || echo 'N/A')"
    echo ""
}

# ============================================================
# 失败项收集
# ============================================================

add_failed() { FAILED_ITEMS+=("$1"); }

print_failed() {
    if [ ${#FAILED_ITEMS[@]} -gt 0 ]; then
        echo ""
        echo -e "${RED}━━━━ 失败项 (${#FAILED_ITEMS[@]}) ━━━━${NC}"
        for item in "${FAILED_ITEMS[@]}"; do
            echo -e "  ${RED}✗${NC} $item"
        done
    fi
}

# ============================================================
# Shell 环境兼容性
# ============================================================

export LC_ALL=C.UTF-8
export LANG=C.UTF-8
if [ -z "${BASH_VERSINFO[0]}" ]; then
    echo "需要 bash 4.0+" >&2
    exit 1
fi
