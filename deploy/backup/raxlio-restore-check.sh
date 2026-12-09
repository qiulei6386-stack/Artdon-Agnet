#!/usr/bin/env bash
# Artdon AI Workflow (raxlio.com) · 恢复演练：把备份还原进一个临时、断网的 PostgreSQL 容器，
# 对比关键表的行数和线上库是否一致，演练完立即删除临时容器。不会碰线上数据库的数据。
# 用法：sudo raxlio-restore-check.sh [备份文件]（默认用最新一份）
set -Eeuo pipefail
BACKUP_ROOT=/var/backups/raxlio.com
COMPOSE_FILE=/data/soulighting-workflow/backend/docker-compose.yml
PG_IMAGE=postgres:16-alpine
CONF=${RAXLIO_BACKUP_CONF:-/etc/raxlio-backup.conf}
[ -f "$CONF" ] && . "$CONF"
DUMP=${1:-$(ls -1t "$BACKUP_ROOT"/db/db-*.dump 2>/dev/null | head -1)}
[ -n "$DUMP" ] && [ -f "$DUMP" ] || { echo "找不到备份文件"; exit 1; }
NAME=raxlio-restore-check-$$
cleanup(){ docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "备份文件：$DUMP（$(du -h "$DUMP" | cut -f1)）"
if [ -f "$DUMP.sha256" ]; then ( cd "$(dirname "$DUMP")" && sha256sum -c --quiet "$(basename "$DUMP").sha256" ) && echo "sha256 校验：OK"; fi

docker run -d --rm --name "$NAME" --network none -e POSTGRES_USER=check -e POSTGRES_PASSWORD=check -e POSTGRES_DB=check "$PG_IMAGE" >/dev/null
for i in $(seq 1 60); do docker exec "$NAME" pg_isready -U check -d check -q && break; sleep 1; done
docker exec -i "$NAME" pg_restore -U check -d check --no-owner --no-privileges --exit-on-error < "$DUMP"
echo "还原：OK"

CNT="SELECT string_agg(format('%s=%s', table_name, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text), ' ' ORDER BY table_name) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
RESTORED=$(docker exec "$NAME" psql -U check -d check -tAc "$CNT")
LIVE=$(docker compose -f "$COMPOSE_FILE" exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tA" <<< "$CNT")
echo; printf '%-34s %10s %10s\n' "表" "备份" "线上"
diffs=0
for kv in $RESTORED; do t=${kv%%=*}; r=${kv#*=}; l=$(tr ' ' '\n' <<< "$LIVE" | awk -F= -v t="$t" '$1==t{print $2}')
  mark=""; [ "$r" != "${l:-?}" ] && { mark="  ← 不同（备份之后线上有新数据属正常）"; diffs=$((diffs+1)); }
  printf '%-34s %10s %10s%s\n' "$t" "$r" "${l:-无}" "$mark"; done
echo; echo "共 $(wc -w <<< "$RESTORED") 张表已还原，$diffs 张与线上行数不同"
