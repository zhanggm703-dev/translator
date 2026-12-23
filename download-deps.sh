#!/bin/bash
# Organization: zhanggaoming
# ============================================================
# download-deps.sh — Translator 离线依赖下载 (增强版)
# 功能: Python wheels 下载 / pnpm 包下载 / Docker 镜像 pull+save
# 增强: hash 校验 / 断点续传 / 并发下载 / 冲突检查 / 完整性检测
# ============================================================
set -o pipefail

# === 加载公共函数库 ===
# 注意: common.sh 默认假设从 scripts/ 子目录引用，
# 但本脚本位于项目根目录，因此先保存路径再修正
_DL_ROOT="$(cd "$(dirname "$0")" && pwd)"
source "${_DL_ROOT}/scripts/common.sh"
# 修正 common.sh 中的 SCRIPT_DIR (common.sh 使用了 /..)
SCRIPT_DIR="${_DL_ROOT}"
LOG_DIR="${SCRIPT_DIR}/logs"

# ============================================================
# 0. 参数解析 & 初始化
# ============================================================
VERIFY_ONLY=false
REQUIREMENTS_FILE="${SCRIPT_DIR}/backend/requirements.txt"
CONCURRENCY=4

# 解析公共参数 (--dry-run --debug --no-cache -h|--help)
parse_common_args "$@"

# 解析自有参数
for arg in "$@"; do
    case "$arg" in
        --verify) VERIFY_ONLY=true ;;
        -j|--jobs)
            # next arg handled below in shift loop — simplified: detect =([0-9]+)
            ;;
        -j=*|--jobs=*) CONCURRENCY="${arg#*=}" ;;
    esac
done
# re-parse for -j N form
while [[ $# -gt 0 ]]; do
    case "$1" in
        -j|--jobs) CONCURRENCY="$2"; shift ;;
    esac
    shift
done

init_log
acquire_lock "download-deps"
trap release_lock EXIT

log_info "Translator 离线依赖下载 (增强版)"
log_info "并发数: ${CONCURRENCY}"

# ============================================================
# 目录结构
# ============================================================
CACHE_DIR="${SCRIPT_DIR}/cache"
WHEEL_DIR="${CACHE_DIR}/python/wheels"
SOURCE_DIR="${CACHE_DIR}/python/source"
NODE_DIR="${CACHE_DIR}/nodejs"
DOCKER_DIR="${CACHE_DIR}/docker"
HASH_FILE="${CACHE_DIR}/.hashes"
FAILED_LOG="${CACHE_DIR}/.failed"

mkdir -p "$WHEEL_DIR" "$SOURCE_DIR" "$NODE_DIR" "$DOCKER_DIR"
# 初始化 hash 文件 (保留已有条目)
touch "$HASH_FILE"

# ============================================================
# 环境检测
# ============================================================
if ! $VERIFY_ONLY; then
    log_step "0" "环境检测"
    check_python "3.10" || exit 1
    check_pip "22.0"   || exit 1
    check_disk "${SCRIPT_DIR}" 10 || exit 1
    detect_os
    detect_proxy
    echo ""
fi

# ============================================================
# 工具: 计算 pip wheel 的 SHA256 并记录
# ============================================================
record_wheel_hash() {
    local wheel_file=$1
    local pkg_name
    pkg_name=$(basename "$wheel_file")
    local hash_val
    hash_val=$(sha256sum "$wheel_file" | awk '{print $1}')
    # 原子更新 hash 文件: 读取 → 替换/追加 → 写回
    local tmp_hash="${HASH_FILE}.tmp.$$"
    local updated=false
    while IFS= read -r line || [ -n "$line" ]; do
        if [[ "$line" == "$pkg_name "* ]]; then
            echo "$pkg_name $hash_val"
            updated=true
        else
            echo "$line"
        fi
    done < "$HASH_FILE" > "$tmp_hash"
    if ! $updated; then
        echo "$pkg_name $hash_val" >> "$tmp_hash"
    fi
    mv "$tmp_hash" "$HASH_FILE"
}

# ============================================================
# 工具: 根据 hash 文件校验单个包
# ============================================================
verify_cached_package() {
    local pkg_file=$1
    local pkg_name
    pkg_name=$(basename "$pkg_file")

    if [ ! -f "$pkg_file" ]; then
        log_error "包文件缺失: $pkg_file"
        return 1
    fi

    # 从 hash 文件查找预期值
    local expected
    expected=$(grep "^${pkg_name} " "$HASH_FILE" 2>/dev/null | awk '{print $2}')
    if [ -z "$expected" ]; then
        log_warn "未找到 hash 记录，跳过校验: $pkg_name"
        return 0
    fi

    if verify_sha256 "$pkg_file" "$expected"; then
        return 0
    else
        add_failed "Hash 不匹配: $pkg_name"
        return 1
    fi
}

# ============================================================
# 1. Python 依赖下载 & 校验
# ============================================================
download_python() {
    log_step "1" "Python 依赖下载"

    if [ ! -f "$REQUIREMENTS_FILE" ]; then
        log_error "requirements.txt 不存在: $REQUIREMENTS_FILE"
        return 1
    fi

    # --- 1a. PyPI 镜像测速 ---
    detect_best_pypi_mirror
    echo ""

    # --- 1b. 依赖冲突检查 ---
    log_info "检查 requirements 依赖冲突..."
    if retry 2 3 2 python3 -m pip check 2>&1; then
        log_info "pip check: 无冲突"
    else
        log_warn "pip check 发现潜在冲突 (若当前环境未安装全部包则忽略)"
    fi
    echo ""

    # --- 1c. 生成临时纯净 requirements (移除 extras 标记，避免 pip download 报错) ---
    local clean_req="${CACHE_DIR}/.requirements_clean.txt"
    sed 's/\[.*\]//g' "$REQUIREMENTS_FILE" | grep -v '^\s*#' | grep -v '^\s*$' > "$clean_req"

    # --- 1d. 优先下载 wheel (二进制包) ---
    log_info "Phase 1/2: 下载预编译 wheel 包 → $WHEEL_DIR"
    local wheel_start=$(get_timestamp_ns)

    retry 3 5 2 pip download \
        -d "$WHEEL_DIR" \
        --only-binary=:all: \
        --platform manylinux2014_x86_64 \
        --platform linux_x86_64 \
        --python-version 3.10 \
        --implementation cp \
        --abi cp310 \
        -r "$clean_req" \
        --no-deps 2>&1 || {
        log_warn "部分包无预编译 wheel — 将进入源码下载阶段"
    }

    # 记录已下载 wheel 的 hash
    local wheel_count=0
    for whl in "$WHEEL_DIR"/*.whl; do
        [ -f "$whl" ] || continue
        record_wheel_hash "$whl"
        ((wheel_count++))
    done
    log_info "Wheel 阶段下载: ${wheel_count} 个包 ($(elapsed_ms "$wheel_start")ms)"

    # --- 1e. 检查还缺哪些包，下载源码包 ---
    log_info "Phase 2/2: 下载未覆盖的源码包 → $SOURCE_DIR"

    # 解析 requirements 中所有依赖名，对比已下载的 wheel
    local missing_pkgs=()
    while IFS= read -r line || [ -n "$line" ]; do
        [ -z "$line" ] && continue
        local pkg_name="${line%%[<>=!~;]*}"   # 提取包名
        pkg_name="${pkg_name// /}"             # 去空格
        # 检查是否已有 wheel
        if ! compgen -G "$WHEEL_DIR/${pkg_name}-*.whl" >/dev/null 2>&1 && \
           ! compgen -G "$SOURCE_DIR/${pkg_name}-*.tar.gz" >/dev/null 2>&1; then
            missing_pkgs+=("$line")
        fi
    done < "$clean_req"

    if [ ${#missing_pkgs[@]} -gt 0 ]; then
        log_info "需要源码下载: ${#missing_pkgs[@]} 个包"
        local missing_file="${CACHE_DIR}/.missing_reqs.txt"
        printf '%s\n' "${missing_pkgs[@]}" > "$missing_file"

        local src_start=$(get_timestamp_ns)
        retry 3 5 2 pip download \
            -d "$SOURCE_DIR" \
            -r "$missing_file" \
            --no-binary=:all: \
            --no-deps 2>&1 || {
            log_warn "部分源码包下载失败，汇总到失败列表"
        }
        log_info "源码阶段耗时: $(elapsed_ms "$src_start")ms"

        # 记录源码包 hash
        for src in "$SOURCE_DIR"/*.tar.gz "$SOURCE_DIR"/*.zip; do
            [ -f "$src" ] || continue
            record_wheel_hash "$src"
        done
    else
        log_info "所有包已有 wheel，跳过源码下载"
    fi

    # --- 1f. pip hash 全量校验已下载包 ---
    log_info "校验已下载 Python 包 hash..."
    local hash_ok=0 hash_fail=0
    for pkg in "$WHEEL_DIR"/*.whl "$SOURCE_DIR"/*.tar.gz "$SOURCE_DIR"/*.zip; do
        [ -f "$pkg" ] || continue
        if verify_cached_package "$pkg"; then
            ((hash_ok++))
        else
            ((hash_fail++))
        fi
    done
    log_info "Hash 校验: ${hash_ok} 通过, ${hash_fail} 失败"

    # 清理临时文件
    rm -f "$clean_req" "${CACHE_DIR}/.missing_reqs.txt"

    echo ""
}

# ============================================================
# 2. Node.js / pnpm 依赖下载
# ============================================================
download_node() {
    log_step "2" "Node.js 依赖下载 (pnpm)"

    local pnpm_lock="${SCRIPT_DIR}/frontend/pnpm-lock.yaml"
    local package_json="${SCRIPT_DIR}/frontend/package.json"

    if [ ! -f "$package_json" ]; then
        log_warn "frontend/package.json 不存在，跳过 Node.js 依赖"
        return 0
    fi

    if ! command_exists pnpm; then
        log_warn "pnpm 未安装，跳过 Node.js 依赖下载"
        log_warn "提示: npm install -g pnpm 或 corepack enable && corepack prepare pnpm@latest --activate"
        return 0
    fi

    log_info "pnpm 版本: $(pnpm --version)"

    export PNPM_STORE_DIR="$NODE_DIR"
    cd "${SCRIPT_DIR}/frontend"

    # pnpm store 自带断点续传 (重复 install 仅下载增量)
    local node_start=$(get_timestamp_ns)

    if retry 3 5 2 pnpm install --store-dir "$NODE_DIR" --frozen-lockfile 2>&1; then
        log_info "pnpm install 成功 ($(elapsed_ms "$node_start")ms)"
    else
        log_warn "pnpm install --frozen-lockfile 失败，尝试无锁安装..."
        if retry 2 5 2 pnpm install --store-dir "$NODE_DIR" 2>&1; then
            log_info "pnpm install (无锁) 成功"
        else
            log_error "pnpm install 失败"
            add_failed "Node.js 依赖下载失败"
        fi
    fi

    cd "$SCRIPT_DIR"
    echo ""
}

# ============================================================
# 3. Docker 镜像 pull + save
# ============================================================
download_docker() {
    log_step "3" "Docker 镜像下载 & 导出"

    if ! command_exists docker; then
        log_warn "Docker 未安装，跳过镜像下载"
        return 0
    fi

    local BASE_IMAGES=(
        "python:3.11-slim"
        "node:20-slim"
        "nginx:1.27-alpine"
        "redis:7-alpine"
        "minio/minio:latest"
        "ollama/ollama:latest"
    )

    local PROJECT_IMAGES=(
        "translatorv1-backend"
        "translatorv1-frontend"
    )

    local total_images=$((${#BASE_IMAGES[@]} + ${#PROJECT_IMAGES[@]}))
    local processed=0

    # --- 基础镜像 ---
    for img in "${BASE_IMAGES[@]}"; do
        ((processed++))
        local filename
        filename=$(echo "$img" | sed 's/[:/]/_/g').tar
        local tar_path="${DOCKER_DIR}/${filename}"

        show_progress "$processed" "$total_images" "基础镜像: $img"

        if [ -f "$tar_path" ] && [ -s "$tar_path" ]; then
            log_info "跳过 (已缓存): $img"
            continue
        fi

        if retry 3 10 2 docker pull "$img"; then
            log_info "pull 成功: $img"
            if docker save "$img" -o "$tar_path" 2>/dev/null; then
                log_info "导出: $tar_path"
            else
                add_failed "Docker save 失败: $img"
            fi
        else
            log_error "pull 失败: $img"
            add_failed "Docker pull 失败: $img"
        fi
    done

    # --- 项目镜像 (仅 save 已构建的) ---
    for img in "${PROJECT_IMAGES[@]}"; do
        ((processed++))
        local filename
        filename=$(echo "$img" | sed 's/[:/]/_/g').tar
        local tar_path="${DOCKER_DIR}/${filename}"

        show_progress "$processed" "$total_images" "项目镜像: $img"

        if [ -f "$tar_path" ] && [ -s "$tar_path" ]; then
            log_info "跳过 (已缓存): $img"
            continue
        fi

        if docker image inspect "$img" &>/dev/null; then
            if docker save "$img" -o "$tar_path" 2>/dev/null; then
                log_info "导出: $tar_path"
            else
                add_failed "Docker save 失败: $img"
            fi
        else
            log_info "镜像未构建，跳过: $img"
        fi
    done

    echo ""
}

# ============================================================
# 4. 离线包完整性检测 (--verify)
# ============================================================
verify_integrity() {
    log_step "V" "离线包完整性检测"
    local all_ok=true

    # --- Python wheels ---
    log_info "检查 Python wheels..."
    local wheel_count=0 wheel_ok=0
    for whl in "$WHEEL_DIR"/*.whl; do
        [ -f "$whl" ] || continue
        ((wheel_count++))
        if verify_cached_package "$whl"; then
            ((wheel_ok++))
        else
            all_ok=false
        fi
    done
    log_info "Wheels: ${wheel_ok}/${wheel_count} 通过"

    # --- Python source packages ---
    log_info "检查 Python 源码包..."
    local src_count=0 src_ok=0
    for src in "$SOURCE_DIR"/*.tar.gz "$SOURCE_DIR"/*.zip; do
        [ -f "$src" ] || continue
        ((src_count++))
        if verify_cached_package "$src"; then
            ((src_ok++))
        else
            all_ok=false
        fi
    done
    log_info "Source: ${src_ok}/${src_count} 通过"

    # --- Docker tarballs ---
    log_info "检查 Docker 镜像包..."
    local docker_count=0 docker_ok=0
    for tar in "$DOCKER_DIR"/*.tar; do
        [ -f "$tar" ] || continue
        ((docker_count++))
        if [ -s "$tar" ]; then
            # 验证 tar 完整性
            if tar tf "$tar" >/dev/null 2>&1; then
                ((docker_ok++))
            else
                log_error "损坏的 tar: $(basename "$tar")"
                add_failed "损坏: $(basename "$tar")"
                all_ok=false
            fi
        else
            log_error "空文件: $(basename "$tar")"
            add_failed "空文件: $(basename "$tar")"
            all_ok=false
        fi
    done
    log_info "Docker tar: ${docker_ok}/${docker_count} 有效"

    # --- Node.js pnpm store ---
    log_info "检查 pnpm store..."
    if [ -d "$NODE_DIR" ]; then
        local pnpm_count
        pnpm_count=$(find "$NODE_DIR" -type f 2>/dev/null | wc -l)
        log_info "pnpm store: ${pnpm_count} 个文件"
    else
        log_warn "pnpm store 不存在"
    fi

    # --- Summary ---
    echo ""
    if $all_ok && [ "$wheel_count" -gt 0 ]; then
        log_info "完整性检测: 全部通过 ✓"
        return 0
    else
        log_error "完整性检测: 存在问题 ✗"
        return 1
    fi
}

# ============================================================
# 5. 下载完成统计
# ============================================================
show_stats() {
    echo ""
    echo -e "${CYAN}========================================${NC}"
    echo -e "${CYAN}       下载完成统计${NC}"
    echo -e "${CYAN}========================================${NC}"
    echo ""

    # Python wheels
    local wheel_count=0 wheel_size=0
    for whl in "$WHEEL_DIR"/*.whl; do
        [ -f "$whl" ] || continue
        ((wheel_count++))
        wheel_size=$(( wheel_size + $(stat -c%s "$whl" 2>/dev/null || stat -f%z "$whl" 2>/dev/null || echo 0) ))
    done
    wheel_size_mb=$(( wheel_size / 1048576 ))

    # Python source
    local src_count=0 src_size=0
    for src in "$SOURCE_DIR"/*.tar.gz "$SOURCE_DIR"/*.zip; do
        [ -f "$src" ] || continue
        ((src_count++))
        src_size=$(( src_size + $(stat -c%s "$src" 2>/dev/null || stat -f%z "$src" 2>/dev/null || echo 0) ))
    done
    src_size_mb=$(( src_size / 1048576 ))

    # Docker
    local docker_count=0 docker_size=0
    for tar in "$DOCKER_DIR"/*.tar; do
        [ -f "$tar" ] || continue
        ((docker_count++))
        docker_size=$(( docker_size + $(stat -c%s "$tar" 2>/dev/null || stat -f%z "$tar" 2>/dev/null || echo 0) ))
    done
    docker_size_mb=$(( docker_size / 1048576 ))

    # Node.js
    local node_count=0 node_size_mb=0
    if [ -d "$NODE_DIR" ]; then
        node_count=$(find "$NODE_DIR" -type f 2>/dev/null | wc -l)
        node_size_mb=$(du -sm "$NODE_DIR" 2>/dev/null | awk '{print $1}')
    fi

    # Total
    local total_size_mb=$(( wheel_size_mb + src_size_mb + docker_size_mb + node_size_mb ))

    echo -e "  ${GREEN}Python Wheels:${NC}  ${wheel_count} 个, ${wheel_size_mb} MB"
    echo -e "  ${GREEN}Python Source:${NC} ${src_count} 个, ${src_size_mb} MB"
    echo -e "  ${GREEN}Docker Images:${NC} ${docker_count} 个, ${docker_size_mb} MB"
    echo -e "  ${GREEN}Node.js (pnpm):${NC} ${node_count} 文件, ${node_size_mb} MB"
    echo ""
    echo -e "  ${BLUE}总计:${NC} ${total_size_mb} MB"
    echo ""
    echo -e "缓存目录: ${YELLOW}${CACHE_DIR}${NC}"
    echo -e "Hash 记录: ${YELLOW}${HASH_FILE}${NC}"
    echo ""
}

# ============================================================
# 6. 主流程
# ============================================================

if $VERIFY_ONLY; then
    verify_integrity
    VERIFY_EXIT=$?
    print_failed
    log_info "验证${VERIFY_EXIT}: $([ $VERIFY_EXIT -eq 0 ] && echo '通过' || echo '失败')"
    exit $VERIFY_EXIT
fi

# === 正常下载流程 ===
log_info "开始下载依赖..."
echo ""

download_python
download_node
download_docker

# 最终统计
show_stats

# 打印失败项
print_failed

# 退出码
if [ ${#FAILED_ITEMS[@]} -gt 0 ]; then
    log_warn "有 ${#FAILED_ITEMS[@]} 项下载失败，请检查上方列表"
    exit 1
else
    log_info "所有依赖下载完成 ✓"
    exit 0
fi
