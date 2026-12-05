# Soulighting Workflow Standalone Workers

零入侵轻量客户端（无内网穿透，全部主动 HTTPS 连接东京 `https://raxlio.com/api/v1`）。

## 1. 广州只读同步代理 (`gz_erp_sync.py`)

仅做只读读取与加密推送：
- 读取 `/www/server/artdon_runtime/new_erp/reference_rates/latest.json` 参考汇率
- 可选通过只读 MySQL 账号（`GZ_MYSQL_*` 环境变量）批量同步物料成本与库存

```bash
# 本地/广州预览（不发送）
python3 gz_erp_sync.py --dry-run

# 正式推送（token 来自东京 /data/secrets/backend.env 中的 ERP_SYNC_TOKEN）
ERP_SYNC_TOKEN="<your-sync-token>" python3 gz_erp_sync.py
```

## 2. 办公室渲染与 CAD Worker (`office_render_worker.py`)

运行在办公室 `M4 Max` 或 `Windows 渲染机` 上，主动轮询待渲染/CAD 任务：

```bash
# 联调测试模式（执行一次即退出）
WORKER_TOKEN="<your-worker-token>" python3 office_render_worker.py --mock --once

# 生产守护模式（需本机安装 blender / freecadcmd）
WORKER_TOKEN="<your-worker-token>" python3 office_render_worker.py --name "M4-Max-Office"
```
