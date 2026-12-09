# raxlio.com 每日自动备份

| 内容 | 方式 | 保留 |
|---|---|---|
| PostgreSQL 数据库 | `pg_dump` 自定义格式（压缩），备份后用 `pg_restore --list` 校验，并写 sha256 | 每日 14 份 + 每周日 8 周 |
| `/data/uploads`、`/data/pdfs`、`/data/secrets` | `rsync` 硬链接快照（未变化的文件不重复占空间） | 每日 7 份 + 每周日 4 周 |

- **位置**：系统盘 `/var/backups/raxlio.com/`（目录 700、文件 600，仅 root 可读）。数据库和上传文件都在数据盘 `/data`，所以单块盘损坏时备份还在。
- **时间**：每天 03:30（服务器时区 Asia/Shanghai），随机延后最多 10 分钟；关机错过会在开机后补跑。
- **状态**：每次结束写 `/var/backups/raxlio.com/last-status.json`（`ok`、`message`、文件、大小、耗时、剩余空间），以后接告警时读这个文件。
- **保护**：备份盘剩余空间低于 2 GB 时不备份并标记失败；同一时间只允许一个备份在跑；失败不会留下半截文件。
- **不包含**：Redis（只有缓存和限流计数）、代码（在 GitHub）。
- **异地副本**：默认关闭。整台服务器丢失时本机备份也会丢，需要另行配置（见下）。

## 安装 / 更新（只从已合并的 main 部署）

```bash
sudo install -m 0750 raxlio-backup.sh raxlio-restore-check.sh /usr/local/sbin/
sudo install -m 0644 raxlio-backup.service raxlio-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now raxlio-backup.timer
```

## 常用命令

```bash
systemctl list-timers raxlio-backup.timer          # 下次运行时间
sudo systemctl start raxlio-backup.service         # 立即备份一次
sudo journalctl -u raxlio-backup.service -n 50     # 查看日志
sudo cat /var/backups/raxlio.com/last-status.json  # 最近一次结果
sudo /usr/local/sbin/raxlio-restore-check.sh       # 恢复演练（还原到临时断网容器并对比行数，不碰线上库）
```

## 真正需要恢复时

1. 先停 API：`cd /data/soulighting-workflow/backend && sudo docker compose stop api`
2. **先给当前库再做一份备份**：`sudo systemctl start raxlio-backup.service`
3. 还原数据库（会覆盖现有数据）：
   `sudo docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < /var/backups/raxlio.com/db/db-YYYYMMDD-HHMMSS.dump`
4. 还原文件：`sudo rsync -a /var/backups/raxlio.com/files/YYYYMMDD-HHMMSS/uploads/ /data/uploads/`（pdfs、secrets 同理）
5. 启动 API：`sudo docker compose start api`

## 可选：异地副本

在 `/etc/raxlio-backup.conf` 里设置 `RCLONE_REMOTE="远端名:路径"`，并安装、配置 `rclone`。备份里含 `/data/secrets`（各种 API 密钥），**远端必须是 rclone 的加密（crypt）远端**，不要直接放到明文对象存储或任何公开位置（包括 GitHub）。

## 本机测试

脚本里的数据库命令和路径都可以用配置文件覆盖：

```bash
RAXLIO_BACKUP_CONF=./test.conf ./raxlio-backup.sh --dry-run
```
