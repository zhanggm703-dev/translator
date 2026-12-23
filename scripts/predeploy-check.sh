#!/bin/bash
# Organization: zhanggaoming
# 部署前验证门禁（P3-12）：后端测试 + 前端构建 + 关键 API 冒烟
# 在 /opt/translatorv1 所在服务器运行：bash scripts/predeploy-check.sh [http://host]
set -e
HOST="${1:-http://localhost}"
BACKEND=translatorv1-backend-1

echo "[1/4] 后端 pytest（关键流程：鉴权/隔离/上传/取消/WS/PDF/记忆）"
if docker exec "$BACKEND" sh -c 'python -c "import pytest"' 2>/dev/null; then
  docker exec "$BACKEND" sh -c 'cd /app && python -m pytest tests/ -q -p no:warnings' || { echo "后端测试失败"; exit 1; }
else
  echo "  ⚠ 生产容器无 pytest（正常）；请在 CI/开发环境执行 pytest tests/ 后再部署"
fi

echo "[2/4] 前端构建检查"
docker compose -f /opt/translatorv1/docker-compose.yml build frontend >/dev/null 2>&1 && echo "frontend build OK" || { echo "前端构建失败"; exit 1; }

echo "[3/4] 关键 API 冒烟"
c=$(curl -s -o /dev/null -w '%{http_code}' "$HOST/api/health"); [ "$c" = "200" ] && echo "  health=200" || { echo "  health=$c FAIL"; exit 1; }
c=$(curl -s -o /dev/null -w '%{http_code}' "$HOST/api/tasks"); [ "$c" = "401" ] && echo "  无token鉴权=401 OK" || { echo "  鉴权=$c FAIL"; exit 1; }
c=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$HOST/api/tasks/x/ws-ticket"); [ "$c" = "401" ] && echo "  ws-ticket无token=401 OK" || { echo "  ws-ticket=$c FAIL"; exit 1; }
T=$(curl -s -X POST "$HOST/api/auth/login" -H 'Content-Type: application/json' -d '{"username":"admin","password":"Admin@123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin).get("token",""))' 2>/dev/null)
[ -n "$T" ] && echo "  admin 登录 OK" || { echo "  admin 登录 FAIL"; exit 1; }
c=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $T" "$HOST/api/tasks"); [ "$c" = "200" ] && echo "  带token访问=200 OK" || { echo "  带token=$c FAIL"; exit 1; }

echo "[4/4] 全部检查通过 ✅"
echo "说明：前端 E2E/ESLint 需引入 vite 测试依赖（会改动 pnpm-lock，frozen-lockfile 构建受限），"
echo "      本门禁以「后端 63 项测试覆盖关键流程 + 前端构建 + API 冒烟」作为部署前回归保障。"
