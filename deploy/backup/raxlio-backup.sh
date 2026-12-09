#!/usr/bin/env bash
# Artdon AI Workflow (raxlio.com) · 每日备份
# - 数据库：pg_dump 自定义格式（压缩），备份后用 pg_restore --list 校验能被读出，并记录 sha256
# - 文件：/data/uploads、/data/pdfs、/data/secrets 用 rsync 硬链接快照（未变化的文件不占新空间）
# - 位置：系统盘 /var/backups/raxlio.com（数据和数据库都在数据盘 /data，单块盘损坏不会同时丢失）
# - 保留：数据库每日 14 份 + 每周日 8 周；文件每日 7 份 + 每周日 4 周
# - 每次结束写 last-status.json（成功/失败、文件、大小、耗时、剩余空间），供以后告警读取
# 可在 /etc/raxlio-backup.conf（或环境变量 RAXLIO_BACKUP_CONF 指定的文件）覆盖下面的默认值。用法：raxlio-backup.sh [--dry-run]
set -Eeuo pipefail
umask 077

BACKUP_ROOT=/var/backups/raxlio.com
COMPOSE_FILE=/data/soulighting-workflow/backend/docker-compose.yml
FILE_SOURCES="/data/uploads /data/pdfs /data/secrets"
DB_KEEP_DAYS=14
DB_WEEKLY_KEEP_DAYS=56
FILES_KEEP_DAYS=7
FILES_WEEKLY_KEEP_DAYS=30
MIN_FREE_MB=2048
# 默认在 postgres 容器里执行；测试时可以换成本机命令
DB_DUMP_CMD='docker compose -f "$COMPOSE_FILE" exec -T postgres sh -c '"'"'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -Z 6'"'"''
DB_CHECK_CMD='docker compose -f "$COMPOSE_FILE" exec -T postgres pg_restore --list'
# 可选：异地副本（rclone 远端，建议配置为加密 crypt 远端）。留空则不做
RCLONE_REMOTE=""
CONF=${RAXLIO_BACKUP_CONF:-/etc/raxlio-backup.conf}
[ -f "$CONF" ] && . "$CONF"

DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
TS=$(date +%Y%m%d-%H%M%S); DOW=$(date +%u); T0=$(date +%s)
DB_DIR=$BACKUP_ROOT/db; DBW_DIR=$BACKUP_ROOT/db-weekly
F_DIR=$BACKUP_ROOT/files; FW_DIR=$BACKUP_ROOT/files-weekly
STATUS=$BACKUP_ROOT/last-status.json
DB_FILE=""; DB_BYTES=0; SNAP=""; OFFSITE="off"

log(){ echo "[$(date '+%F %T')] $*"; }
json_status(){ # $1=true/false  $2=message
  local free; free=$(df -Pm "$BACKUP_ROOT" | awk 'NR==2{print $4}')
  printf '{"ok":%s,"at":"%s","message":"%s","db_file":"%s","db_bytes":%s,"files_snapshot":"%s","offsite":"%s","duration_s":%s,"free_mb":%s}\n' \
    "$1" "$(date -Iseconds)" "$2" "$DB_FILE" "$DB_BYTES" "$SNAP" "$OFFSITE" "$(( $(date +%s) - T0 ))" "${free:-0}" > "$STATUS.tmp" && mv "$STATUS.tmp" "$STATUS"
}
fail(){ trap - ERR; log "失败：$*"; [ -n "$DB_FILE" ] && rm -f "$DB_FILE.part" "$DB_FILE.toc"; [ -n "$SNAP" ] && rm -rf "$SNAP.part"; json_status false "$*"; exit 1; }
trap 'fail "第 $LINENO 行出错"' ERR

mkdir -p "$DB_DIR" "$DBW_DIR" "$F_DIR" "$FW_DIR"
exec 9>"$BACKUP_ROOT/.lock"; flock -n 9 || { log "已有备份在运行，跳过"; exit 0; }
while [ -e "$DB_DIR/db-$TS.dump" ] || [ -e "$F_DIR/$TS" ]; do sleep 1; TS=$(date +%Y%m%d-%H%M%S); done  # 同一秒内重复运行时不覆盖

FREE=$(df -Pm "$BACKUP_ROOT" | awk 'NR==2{print $4}')
[ "$FREE" -ge "$MIN_FREE_MB" ] || fail "备份盘剩余空间不足：${FREE}MB < ${MIN_FREE_MB}MB"
[ $DRY = 1 ] && { log "dry-run：剩余 ${FREE}MB，目标 $BACKUP_ROOT，文件源 $FILE_SOURCES"; exit 0; }

# ---- 1. 数据库 ----
DB_FILE=$DB_DIR/db-$TS.dump
log "导出数据库 → $DB_FILE"
eval "$DB_DUMP_CMD" > "$DB_FILE.part" || fail "数据库导出失败（pg_dump 返回错误，数据库容器可能没在运行）"
[ -s "$DB_FILE.part" ] || fail "数据库导出为空"
eval "$DB_CHECK_CMD" < "$DB_FILE.part" > "$DB_FILE.toc" || fail "导出的文件无法被 pg_restore 读取"
TABLES=$(grep -c " TABLE DATA " "$DB_FILE.toc" || true)
[ "$TABLES" -gt 0 ] || fail "导出的文件里没有任何表数据"
mv "$DB_FILE.part" "$DB_FILE"; rm -f "$DB_FILE.toc"
DB_BYTES=$(stat -c %s "$DB_FILE")
( cd "$DB_DIR" && sha256sum "$(basename "$DB_FILE")" > "$(basename "$DB_FILE").sha256" )
log "数据库完成：$DB_BYTES 字节，$TABLES 张表的数据"
[ "$DOW" = 7 ] && ln -f "$DB_FILE" "$DBW_DIR/" && ln -f "$DB_FILE.sha256" "$DBW_DIR/"

# ---- 2. 文件快照（硬链接到上一份，未变化的文件不重复占空间）----
SNAP=$F_DIR/$TS; PREV=$(ls -1d "$F_DIR"/2* 2>/dev/null | grep -v "/$TS$" | tail -1 || true)
mkdir -p "$SNAP.part"
for src in $FILE_SOURCES; do
  [ -d "$src" ] || { log "跳过不存在的目录 $src"; continue; }
  name=$(basename "$src"); link=()
  [ -n "$PREV" ] && [ -d "$PREV/$name" ] && link=(--link-dest="$PREV/$name")
  rsync -a --delete "${link[@]}" "$src/" "$SNAP.part/$name/" || fail "复制 $src 失败"
done
mv "$SNAP.part" "$SNAP"
log "文件快照完成：$SNAP（$(du -sh "$SNAP" | cut -f1)，与上一份相同的文件为硬链接）"
[ "$DOW" = 7 ] && cp -al "$SNAP" "$FW_DIR/$TS"

# ---- 3. 清理过期备份（只动本目录里按日期命名的文件）----
find "$DB_DIR"  -maxdepth 1 -name 'db-*.dump*' -mtime +"$DB_KEEP_DAYS" -delete
find "$DBW_DIR" -maxdepth 1 -name 'db-*.dump*' -mtime +"$DB_WEEKLY_KEEP_DAYS" -delete
find "$F_DIR"  -mindepth 1 -maxdepth 1 -type d -name '2*' -mtime +"$FILES_KEEP_DAYS" -exec rm -rf {} +
find "$FW_DIR" -mindepth 1 -maxdepth 1 -type d -name '2*' -mtime +"$FILES_WEEKLY_KEEP_DAYS" -exec rm -rf {} +
find "$F_DIR" -mindepth 1 -maxdepth 1 -type d -name '*.part' -mmin +600 -exec rm -rf {} +

# ---- 4. 可选：异地副本 ----
if [ -n "$RCLONE_REMOTE" ]; then
  if command -v rclone >/dev/null; then
    rclone copy "$DB_DIR" "$RCLONE_REMOTE/db" --max-age 3d && rclone copy "$SNAP" "$RCLONE_REMOTE/files/latest" && OFFSITE="ok" || OFFSITE="failed"
  else OFFSITE="rclone-missing"; fi
fi

json_status true "备份完成"
log "全部完成，用时 $(( $(date +%s) - T0 )) 秒；异地副本：$OFFSITE"
