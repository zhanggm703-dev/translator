# Translator 离线部署指南

## 目录结构

```
translatorv1/
├── cache/                    # 本地依赖缓存
│   ├── python/              # Python wheel 文件
│   ├── nodejs/              # Node.js 包缓存
│   └── docker/              # Docker 镜像 tar 文件
├── ollama-models/           # Ollama 模型文件（已有）
├── download-deps.sh         # 下载依赖脚本
├── start-offline.sh         # 离线启动脚本
└── ...
```

## 使用方法

### 1. 首次准备（需要联网）

在有网络的机器上运行：

```bash
cd /opt/translatorv1
./download-deps.sh
```

这会下载所有依赖到 `cache/` 目录：
- Python 包 (fastapi, celery, redis 等)
- Node.js 包 (vue, element-plus, vite 等)
- Docker 基础镜像 (python, node, nginx, redis, minio, ollama)

### 2. 离线部署（无需联网）

将整个 `translatorv1/` 目录复制到目标机器后：

```bash
cd /opt/translatorv1
./start-offline.sh
```

### 3. 正常启动（需要联网）

```bash
cd /opt/translatorv1
./start.sh
```

## 脚本说明

| 脚本 | 用途 | 是否需要联网 |
|------|------|-------------|
| `install.sh` | 安装系统依赖（Docker等） | 是（仅首次） |
| `download-deps.sh` | 下载项目依赖到本地 | 是（仅首次） |
| `start.sh` | 正常启动服务 | 是 |
| `start-offline.sh` | 离线启动服务 | 否 |
| `stop.sh` | 停止服务 | 否 |

## 缓存大小估算

- Python 包: ~200MB
- Node.js 包: ~150MB
- Docker 基础镜像: ~2GB
- Ollama 模型: ~21GB（已在 ollama-models/）

**总计: ~25GB**

## 更新依赖

如果修改了 `requirements.txt` 或 `package.json`：

```bash
# 重新下载依赖
./download-deps.sh

# 重新构建并启动
./start.sh
```

## 注意事项

1. **首次部署必须联网**：运行 `install.sh` 和 `download-deps.sh`
2. **Ollama 模型**：已在 `ollama-models/` 目录，无需重复下载
3. **Docker 镜像**：基础镜像会缓存，项目镜像需要联网构建
4. **跨平台**：缓存的 wheel 文件是 x86_64 架构，ARM 机器需要重新下载
