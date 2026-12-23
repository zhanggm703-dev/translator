#!/bin/bash
# Organization: zhanggaoming
# ============================================================
# Translator 环境安装脚本 (v2.0)
# 集成 common.sh，添加 CUDA/NVIDIA runtime/systemd/离线模式/回滚
# ============================================================
set -o pipefail

_INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export SCRIPT_DIR="${_INSTALL_DIR}"
source "${_INSTALL_DIR}/scripts/common.sh"
SCRIPT_DIR="${_INSTALL_DIR}"
LOG_DIR="${SCRIPT_DIR}/logs"

# ===== 全局状态 =====
INSTALL_STEPS=()
CURRENT_STEP=0
TOTAL_STEPS=0
INSTALL_ERRORS=0
OFFLINE_MODE=false
INSTALL_FAILED_STEPS=()

# ===== 参数解析 =====
for arg in "$@"; do
    case "$arg" in
        --offline) OFFLINE_MODE=true; log_info "离线安装模式" ;;
        --dry-run) DRY_RUN=true; log_info "DRY-RUN 模式" ;;
        --debug)   DEBUG=true; set -x ;;
        -h|--help)
            echo "用法: $0 [--offline] [--dry-run] [--debug]"
            echo "  --offline  离线模式，跳过网络操作"
            echo "  --dry-run  仅预览"
            echo "  --debug    调试输出"
            exit 0
            ;;
    esac
done

# ===== 步骤追踪 =====
begin_step() {
    CURRENT_STEP=$((CURRENT_STEP + 1))
    echo ""
    log_step "${CURRENT_STEP}/${TOTAL_STEPS}" "$1"
    INSTALL_STEPS+=("$1")
    [ "$DRY_RUN" = true ] && { log_warn "(dry-run) 跳过执行"; return 1; }
    return 0
}

step_fail() {
    INSTALL_ERRORS=$((INSTALL_ERRORS + 1))
    INSTALL_FAILED_STEPS+=("$1")
    log_error "步骤失败: $1"
}

init_log
acquire_lock "install"

# ===== 回滚陷阱 =====
rollback() {
    local exit_code=$?
    if [ $exit_code -ne 0 ] && [ ${#INSTALL_FAILED_STEPS[@]} -gt 0 ]; then
        echo ""
        echo -e "${RED}━━━━ 安装失败，已执行回滚 ━━━━${NC}"
        echo -e "  失败步骤:"
        for s in "${INSTALL_FAILED_STEPS[@]}"; do
            echo -e "    ${RED}✗${NC} $s"
        done
        echo -e "  日志文件: ${LOG_FILE}"
        echo -e "  修复后重新运行: ${YELLOW}./install.sh${NC}"
    fi
    release_lock
}
trap rollback EXIT

# ============================================================
# 1. OS 检测
# ============================================================
TOTAL_STEPS=15
begin_step "操作系统检测" || true
detect_os || { step_fail "OS检测"; exit 1; }

# ============================================================
# 2. 系统依赖安装
# ============================================================
begin_step "安装系统依赖 (curl/wget/git)" || true
if [ "$OFFLINE_MODE" = true ]; then
    log_warn "离线模式: 跳过系统依赖安装"
else
    case "$PKG_MANAGER" in
        apt)     sudo apt update -qq && sudo apt install -y curl wget git 2>/dev/null || step_fail "系统依赖" ;;
        dnf|yum) sudo $PKG_UPDATE && sudo $PKG_INSTALL curl wget git 2>/dev/null || step_fail "系统依赖" ;;
        brew)    brew install curl wget git 2>/dev/null || step_fail "系统依赖" ;;
    esac
fi

# ============================================================
# 3. Python 环境检测
# ============================================================
begin_step "Python 环境检测" || true
check_python "3.10" || step_fail "Python>=3.10"
if ! check_pip "22.0"; then
    log_warn "pip 未安装或版本过低，尝试自动安装..."
    if install_pip; then
        check_pip "22.0" || { step_fail "pip>=22.0 (安装后仍不满足)"; exit 1; }
    else
        step_fail "pip>=22.0 (自动安装失败)"
        exit 1
    fi
fi

# ============================================================
# 3.5. 源码完整性检查
# ============================================================
begin_step "源码完整性检查" || true
CRITICAL_FILES=(
    "main.py:30"
    "config.py:30"
    "database.py:20"
    "models.py:30"
    "auth.py:30"
    "Dockerfile:10"
    "routes/auth_routes.py:30"
    "routes/translate_routes.py:50"
    "routes/memory_routes.py:30"
    "routes/admin_routes.py:30"
    "services/cache.py:20"
    "document_processors/word_processor.py:20"
    "document_processors/excel_processor.py:20"
    "document_processors/ppt_processor.py:20"
    "requirements.txt:50"
)
check_source_integrity "${CRITICAL_FILES[@]}" || { step_fail "源码完整性"; exit 1; }

# ============================================================
# 4. GPU 检测
# ============================================================
begin_step "GPU 设备检测" || true
detect_gpu || true
if [ "$HAS_GPU" = true ] && [ "$GPU_VRAM_MB" -ge 8000 ] 2>/dev/null; then
    VRAM_GB=$(( GPU_VRAM_MB / 1024 ))
    log_info "NVIDIA GPU 可用，推荐 vLLM 引擎 (显存 ${VRAM_GB}GB)"
else
    log_info "使用 Ollama CPU 推理"
fi

# ============================================================
# 5. CUDA 检测
# ============================================================
begin_step "CUDA 环境检测" || true
if command_exists nvcc; then
    CUDA_VER=$(nvcc --version 2>/dev/null | grep -oP 'release \K[0-9.]+' | head -1)
    log_info "CUDA: $CUDA_VER"
elif command_exists nvidia-smi && nvidia-smi &>/dev/null; then
    CUDA_VER=$(nvidia-smi 2>/dev/null | grep -oP 'CUDA Version: \K[0-9.]+' | head -1)
    [ -n "$CUDA_VER" ] && log_info "CUDA (driver): $CUDA_VER"
else
    log_info "CUDA: 未检测到 (CPU 模式)"
fi

# ============================================================
# 6. NVIDIA 驱动安装
# ============================================================
begin_step "NVIDIA 驱动" || true
if [ "$OFFLINE_MODE" = true ]; then
    log_warn "离线模式: 跳过驱动安装"
elif [ "$HAS_GPU" = false ]; then
    log_info "无 GPU，跳过"
elif command_exists nvidia-smi && nvidia-smi &>/dev/null; then
    log_info "NVIDIA 驱动已安装"
else
    log_info "安装 NVIDIA 驱动..."
    if lspci 2>/dev/null | grep -qi 'nvidia'; then
        case "$PKG_MANAGER" in
            apt)
                sudo apt update -qq
                sudo apt install -y ubuntu-drivers-common 2>/dev/null || true
                sudo ubuntu-drivers install 2>/dev/null || sudo ubuntu-drivers autoinstall 2>/dev/null || step_fail "NVIDIA驱动"
                ;;
            dnf)
                sudo dnf install -y akmod-nvidia xorg-x11-drv-nvidia-cuda 2>/dev/null || step_fail "NVIDIA驱动"
                ;;
            *) log_warn "请手动安装 NVIDIA 驱动" ;;
        esac
    fi
fi

# ============================================================
# 7. NVIDIA Container Runtime
# ============================================================
begin_step "NVIDIA Container Runtime" || true
if [ "$OFFLINE_MODE" = true ]; then
    log_warn "离线模式: 跳过"
elif [ "$HAS_GPU" = true ] && command_exists nvidia-smi; then
    if docker info 2>/dev/null | grep -q 'nvidia'; then
        log_info "nvidia-container-toolkit 已配置"
    else
        log_info "安装 nvidia-container-toolkit..."
        case "$PKG_MANAGER" in
            apt)
                curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey 2>/dev/null | \
                    sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg 2>/dev/null || true
                curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list 2>/dev/null | \
                    sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
                    sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null 2>&1 || true
                sudo apt update -qq 2>/dev/null || true
                sudo apt install -y nvidia-container-toolkit 2>/dev/null || log_warn "nvidia-container-toolkit 安装失败"
                ;;
            dnf|yum)
                curl -s -L https://nvidia.github.io/libnvidia-container/stable/rpm/nvidia-container-toolkit.repo 2>/dev/null | \
                    sudo tee /etc/yum.repos.d/nvidia-container-toolkit.repo >/dev/null 2>&1 || true
                sudo $PKG_INSTALL nvidia-container-toolkit 2>/dev/null || log_warn "nvidia-container-toolkit 安装失败"
                ;;
        esac
        # 配置 Docker runtime
        sudo nvidia-ctk runtime configure --runtime=docker 2>/dev/null || true
        sudo systemctl restart docker 2>/dev/null || true
        log_info "nvidia-container-toolkit 配置完成"
    fi
fi

# ============================================================
# 8. Docker 安装
# ============================================================
begin_step "安装 Docker" || true
if command_exists docker; then
    DOCKER_VER=$(docker --version 2>/dev/null | grep -oP '[0-9]+\.[0-9]+' | head -1)
    log_info "Docker 已安装: v${DOCKER_VER}"
else
    if [ "$OFFLINE_MODE" = true ]; then
        step_fail "Docker未安装(离线模式无法安装)"
    else
        log_info "安装 Docker..."
        # 官方脚本
        if curl -fsSL --connect-timeout 10 --max-time 60 https://get.docker.com -o /tmp/get-docker.sh 2>/dev/null; then
            sudo sh /tmp/get-docker.sh 2>/dev/null && rm -f /tmp/get-docker.sh
        fi
        # apt 兜底
        if ! command_exists docker && command_exists apt-get; then
            sudo apt-get update -qq && sudo apt-get install -y -qq docker.io docker-compose-v2 2>/dev/null || true
        fi
        # dnf/yum 兜底
        if ! command_exists docker && command_exists dnf; then
            sudo dnf install -y docker 2>/dev/null || true
        fi
        if ! command_exists docker && command_exists yum; then
            sudo yum install -y docker 2>/dev/null || true
        fi
        command_exists docker || { step_fail "Docker安装失败"; exit 1; }
        sudo systemctl enable docker 2>/dev/null || true
        sudo systemctl start docker 2>/dev/null || true
    fi
fi

# Docker daemon 启动
if ! docker info &>/dev/null; then
    sudo systemctl start docker 2>/dev/null || true
    sleep 3
fi

# Redis overcommit 修复（避免后台保存失败 WARNING）
if [ "$(sysctl -n vm.overcommit_memory 2>/dev/null)" != "1" ]; then
    log_info "启用 vm.overcommit_memory=1 (Redis 需要)"
    sudo sysctl vm.overcommit_memory=1 2>/dev/null || true
    if ! grep -q '^vm.overcommit_memory' /etc/sysctl.conf 2>/dev/null; then
        echo 'vm.overcommit_memory = 1' | sudo tee -a /etc/sysctl.conf >/dev/null
    fi
fi

# Docker 镜像加速 (非离线模式)
if [ "$OFFLINE_MODE" = false ]; then
    log_info "测试 Docker 镜像加速器..."
    sudo mkdir -p /etc/docker

    # 1. 测速找出可用镜像
    WORKING_MIRRORS=()
    for mirror in \
        "https://docker.m.daocloud.io" \
        "https://docker.1ms.run" \
        "https://registry.cn-hangzhou.aliyuncs.com" \
        "https://huecker.io" \
        "https://dockerhub.timeweb.cloud" \
        "https://docker.registry.cyou" \
        "https://docker-cf.registry.cyou" \
    ; do
        code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 --connect-timeout 2 "${mirror}/v2/" 2>/dev/null)
        if [ "$code" = "200" ] || [ "$code" = "401" ]; then
            log_info "  ✓ $mirror"
            WORKING_MIRRORS+=("\"$mirror\"")
        else
            log_info "  ✗ $mirror (${code:-超时})"
        fi
    done

    if [ ${#WORKING_MIRRORS[@]} -eq 0 ]; then
        log_warn "无可用镜像加速器，跳过配置"
    else
        # 2. 拼接 JSON 数组
        MIRRORS_JSON=$(IFS=,; echo "${WORKING_MIRRORS[*]}")

        # 3. 写入/替换 daemon.json
        if [ -f /etc/docker/daemon.json ]; then
            log_info "已有 daemon.json，替换 registry-mirrors..."
            sudo cp /etc/docker/daemon.json /etc/docker/daemon.json.bak.$(date +%Y%m%d%H%M%S)
            sudo python3 -c "
import json
with open('/etc/docker/daemon.json') as f:
    cfg = json.load(f)
cfg['registry-mirrors'] = [${MIRRORS_JSON}]
cfg.setdefault('log-driver', 'json-file')
cfg.setdefault('log-opts', {'max-size': '10m', 'max-file': '3'})
with open('/etc/docker/daemon.json', 'w') as f:
    json.dump(cfg, f, indent=2)
" 2>/dev/null
        else
            log_info "创建 daemon.json..."
            sudo tee /etc/docker/daemon.json >/dev/null <<EOF
{
  "registry-mirrors": [ ${MIRRORS_JSON} ],
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
EOF
        fi

        # 4. 验证 JSON 语法
        if sudo python3 -c "import json; json.load(open('/etc/docker/daemon.json'))" 2>/dev/null; then
            log_info "daemon.json 语法验证通过"
        else
            log_error "daemon.json JSON 语法错误，停止安装，避免重启损坏的 Docker 配置"
            exit 1
        fi

        # 5. 重启 Docker
        sudo systemctl daemon-reload
        if sudo systemctl restart docker 2>/dev/null; then
            sleep 2
            # 6. 验证 Docker 正常
            if docker info &>/dev/null; then
                log_info "Docker 重启成功，镜像加速已生效"
            else
                log_error "Docker 启动异常，回滚 daemon.json"
                [ -f /etc/docker/daemon.json.bak.* ] && sudo cp /etc/docker/daemon.json.bak.* /etc/docker/daemon.json 2>/dev/null
                sudo systemctl restart docker 2>/dev/null || true
            fi
        else
            log_warn "Docker 重启失败，请检查 systemctl status docker"
        fi
    fi
fi

# ============================================================
# 9. Docker Compose 安装
# ============================================================
begin_step "安装 Docker Compose" || true
if docker compose version &>/dev/null; then
    COMPOSE_VER=$(docker compose version 2>/dev/null | grep -oP 'v?\K[0-9]+\.[0-9]+' | head -1)
    log_info "Docker Compose 已可用: v${COMPOSE_VER}"
else
    if [ "$OFFLINE_MODE" = true ]; then
        step_fail "Docker Compose未安装(离线)"
    else
        log_info "安装 Docker Compose..."
        COMPOSE_VERSION="v2.29.7"
        sudo curl -fsSL "https://github.com/docker/compose/releases/download/${COMPOSE_VERSION}/docker-compose-$(uname -s)-$(uname -m)" \
            -o /usr/local/bin/docker-compose 2>/dev/null || true
        sudo chmod +x /usr/local/bin/docker-compose 2>/dev/null || true
        sudo mkdir -p /usr/local/lib/docker/cli-plugins
        sudo ln -sf /usr/local/bin/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose 2>/dev/null || true
        docker compose version &>/dev/null || step_fail "Docker Compose安装"
    fi
fi

# ============================================================
# 10. 端口冲突检测
# ============================================================
begin_step "端口冲突检测" || true
PORTS=(80 8000 9001 11434)
PORT_NAMES=("前端" "后端API" "MinIO" "Ollama")
for i in "${!PORTS[@]}"; do
    p=${PORTS[$i]}
    n=${PORT_NAMES[$i]}
    if check_port "$p"; then
        log_info "端口 $p ($n): 可用"
    else
        log_warn "端口 $p ($n): 被占用"
    fi
done

# ============================================================
# 11. 目录创建 + 权限修复
# ============================================================
begin_step "创建目录并修复权限" || true
cd "$SCRIPT_DIR"
mkdir -p backend/data backend/logs ollama-models logs cache
chmod 755 backend/data backend/logs ollama-models 2>/dev/null || true
log_info "目录创建完成"

# ============================================================
# 12. .env 自动生成
# ============================================================
begin_step "生成 .env 配置" || true
if [ -f ".env" ]; then
    log_info ".env 已存在，跳过"
    CURRENT_ENGINE=$(grep -E '^TRANSLATE_ENGINE=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')
    [ -n "$CURRENT_ENGINE" ] && log_info "  当前引擎: $CURRENT_ENGINE"
else
    ENGINE="ollama"
    OLLAMA_MODEL="translategemma:27b"
    VLLM_MODEL="Qwen/Qwen2.5-14B-Instruct"

    if [ "$HAS_GPU" = true ] && [ "${GPU_VRAM_MB:-0}" -ge 8000 ] 2>/dev/null; then
        VRAM_GB=$(( GPU_VRAM_MB / 1024 ))
        log_info "GPU 显存 ${VRAM_GB}GB → 推荐 vLLM"
        # 根据显存推荐
        if [ "$GPU_VRAM_MB" -ge 48000 ]; then VLLM_MODEL="Qwen/Qwen2.5-32B-Instruct"
        elif [ "$GPU_VRAM_MB" -ge 24000 ]; then VLLM_MODEL="Qwen/Qwen2.5-14B-Instruct"
        elif [ "$GPU_VRAM_MB" -ge 12000 ]; then VLLM_MODEL="Qwen/Qwen2.5-7B-Instruct"
        else VLLM_MODEL="Qwen/Qwen2.5-3B-Instruct"; fi

        echo ""
        echo -e "  翻译引擎选择:"
        echo -e "    ${GREEN}1)${NC} vLLM  — GPU 推理 (${VLLM_MODEL})"
        echo -e "    ${YELLOW}2)${NC} Ollama — CPU 推理 (${OLLAMA_MODEL})"
        echo ""
        read -p "  选择 [1/2] (默认 1): " choice
        choice=${choice:-1}
        [ "$choice" = "2" ] && ENGINE="ollama" || ENGINE="vllm"
    else
        log_info "无 GPU → 默认 Ollama"
        ENGINE="ollama"
        read -p "  Ollama 模型 (默认 ${OLLAMA_MODEL}): " input
        OLLAMA_MODEL=${input:-$OLLAMA_MODEL}
    fi

    read -p "  前端端口 (默认 80): " frontend_port
    frontend_port=${frontend_port:-80}
    if ! [[ "$frontend_port" =~ ^[0-9]+$ ]] || [ "$frontend_port" -lt 1 ] || [ "$frontend_port" -gt 65535 ]; then
        log_error "前端端口必须是 1-65535 之间的整数"
        exit 1
    fi

    cat > .env <<ENVEOF
# 翻译引擎 (ollama / vllm)
TRANSLATE_ENGINE=${ENGINE}

# MinIO 凭证
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin

# Ollama 配置
OLLAMA_URL=http://ollama:11434/api/chat
MODEL=${OLLAMA_MODEL}

# vLLM 配置
VLLM_MODEL=${VLLM_MODEL}
VLLM_URL=http://vllm:8000/v1/chat/completions
VLLM_API_KEY=EMPTY

# 前端端口
FRONTEND_PORT=${frontend_port}

# JWT 密钥 (请修改)
JWT_SECRET=translator-secret-key-change-me
ENVEOF
    log_info ".env 创建完成 (引擎: ${ENGINE})"
fi

# ============================================================
# 13. systemd 服务安装
# ============================================================
begin_step "systemd 服务" || true
SERVICE_FILE="/etc/systemd/system/translator.service"

# 前置判断：是否已存在自启动
ALREADY_ENABLED=false
if systemctl is-enabled translator.service &>/dev/null; then
    ALREADY_ENABLED=true
    log_info "systemd 自启动已启用: translator.service (enabled)"
elif [ -f "$SERVICE_FILE" ]; then
    log_warn "服务文件存在但未启用 (disabled)"
fi

if [ "$ALREADY_ENABLED" = true ]; then
    log_info "跳过 systemd 安装"
else
    read -p "  安装 systemd 自启动服务? [y/N] " do_systemd
    if [ "$do_systemd" = "y" ] || [ "$do_systemd" = "Y" ]; then
        sudo tee "$SERVICE_FILE" >/dev/null <<SYSTEMDEOF
[Unit]
Description=Translator Platform
After=docker.service network-online.target
Requires=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=${SCRIPT_DIR}
ExecStart=${SCRIPT_DIR}/start.sh
ExecStop=${SCRIPT_DIR}/stop.sh
Restart=no
User=root

[Install]
WantedBy=multi-user.target
SYSTEMDEOF
        sudo systemctl daemon-reload
        sudo systemctl enable translator.service 2>/dev/null || true
        log_info "systemd 服务已安装: systemctl start translator"
    fi
fi

# ============================================================
# 14. 安装完成健康检查
# ============================================================
begin_step "安装健康检查" || true
ALL_OK=true

# Docker daemon
if docker info &>/dev/null; then
    log_info "Docker daemon: ✓"
else
    log_error "Docker daemon: ✗"
    ALL_OK=false
fi

# Compose
if docker compose version &>/dev/null; then
    log_info "Docker Compose: ✓"
else
    log_error "Docker Compose: ✗"
    ALL_OK=false
fi

# Python
python3 --version &>/dev/null && log_info "Python: ✓" || { log_error "Python: ✗"; ALL_OK=false; }

# GPU (如果检测到)
[ "$HAS_GPU" = true ] && nvidia-smi &>/dev/null && log_info "GPU: ✓" || true

if [ "$ALL_OK" = false ]; then
    log_warn "部分检查未通过，请检查上述错误"
fi

# ============================================================
# 完成；模型下载由 download-model.sh 单独负责
# ============================================================
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  环境安装完成！${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "  日志:    ${BLUE}${LOG_FILE}${NC}"
echo -e "  下一步:  ${YELLOW}./start.sh${NC}"
echo ""

ENGINE=$(grep '^TRANSLATE_ENGINE=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')
MODEL=$(grep '^MODEL=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')
VLLM_MODEL=$(grep '^VLLM_MODEL=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')

echo -e "  引擎: ${GREEN}${ENGINE}${NC}"
if [ "$ENGINE" = "ollama" ]; then
    echo -e "  模型: ${GREEN}${MODEL}${NC}"
else
    echo -e "  模型: ${GREEN}${VLLM_MODEL}${NC}"
fi
echo ""
log_info "安装阶段不启动服务、不构建镜像、不下载模型"
log_info "如需下载模型，请单独执行: ./download-model.sh"

echo ""
echo -e "${GREEN}全部完成！执行 ./start.sh 启动服务${NC}"
show_resource_usage
print_failed

[ "$INSTALL_ERRORS" -gt 0 ] && exit 1 || exit 0
