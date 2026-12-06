#!/bin/bash
# 本地运行：后端 API + 前端页面同一个端口（http://127.0.0.1:${PORT:-8100}/）。只连本机数据库，不读生产密钥。
# 需要：本机 PostgreSQL（DATABASE_URL），Python 环境装好 backend/requirements.txt。
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
export DATABASE_URL="${DATABASE_URL:-postgresql://soulighting:soulighting@127.0.0.1:55432/soulighting}"
export REDIS_URL="${REDIS_URL:-redis://127.0.0.1:6399/0}"      # 本地可不装 Redis：发布失败会被忽略
export JWT_SECRET="${JWT_SECRET:-local-dev-only}"
export ADMIN_USER="${ADMIN_USER:-admin}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-local-admin}"           # 仅本地；与生产无关
export PDF_DIR="${PDF_DIR:-$HERE/dev/.data/pdfs}" UPLOAD_DIR="${UPLOAD_DIR:-$HERE/dev/.data/uploads}"
export SERVE_STATIC_DIR="$HERE" DISCOVERY_ALLOW_SAMPLES=1
mkdir -p "$PDF_DIR" "$UPLOAD_DIR"
cd "$HERE/backend"
exec "${PYTHON:-python3}" -m uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8100}"
