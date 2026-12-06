"""Schedule rules for lead-search plans.

Rules are stored as local wall-clock time in an IANA time zone (e.g. every Monday 09:30 Asia/Ho_Chi_Minh);
every actual event is stored in UTC.

Daylight-saving policy (documented in the UI):
* a local time that does not exist (spring-forward gap) runs at the first valid minute after the gap;
* a local time that occurs twice (fall-back) runs once, at the first occurrence.

Missed-run policy (server down or busy when a run was due):
* missed by up to MISSED_GRACE -> run once now ("补跑"), never a backlog of several runs;
* missed by more -> one "missed" record is written for the timeline and the plan moves on to its next time.
"""
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
BJT = ZoneInfo("Asia/Shanghai")
MISSED_GRACE = timedelta(hours=6)
KINDS = ("once", "daily", "weekly")
WEEKDAYS_ZH = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"未知时区：{name}（请使用 IANA 名称，例如 Asia/Ho_Chi_Minh）")


def parse_hhmm(text: str) -> time:
    try:
        hh, mm = (text or "").strip().split(":")
        return time(int(hh), int(mm))
    except Exception:
        raise ValueError(f"时间格式应为 HH:MM，收到：{text!r}")


def localize(day: date, at: time, tz: ZoneInfo) -> datetime:
    """Local wall-clock time -> aware datetime, applying the DST policy above."""
    naive = datetime.combine(day, at)
    first = naive.replace(tzinfo=tz, fold=0)
    # 不存在的时刻：转 UTC 再转回来会变成另一个钟点
    back = first.astimezone(UTC).astimezone(tz).replace(tzinfo=None)
    if back != naive:
        probe = first.astimezone(UTC)
        while probe.astimezone(tz).replace(tzinfo=None) < naive:
            probe += timedelta(minutes=1)
        return probe.astimezone(tz)
    return first


def validate_rule(rule: dict[str, Any]) -> dict[str, Any]:
    kind = rule.get("kind") or "weekly"
    if kind not in KINDS:
        raise ValueError(f"不支持的执行方式：{kind}")
    tz_name = rule.get("timezone") or "UTC"
    zone(tz_name)
    out: dict[str, Any] = {"kind": kind, "timezone": tz_name}
    if kind == "once":
        run_at = rule.get("run_at_local") or ""
        try:
            local = datetime.fromisoformat(run_at)
        except Exception:
            raise ValueError("一次性计划需要填写当地日期和时间")
        out["run_at_local"] = local.strftime("%Y-%m-%dT%H:%M")
        return out
    out["time"] = parse_hhmm(rule.get("time") or "09:00").strftime("%H:%M")
    if kind == "weekly":
        days = sorted({int(d) for d in (rule.get("days") or []) if 0 <= int(d) <= 6})
        if not days:
            raise ValueError("每周计划至少选择一天")
        out["days"] = days
    return out


def occurrences(rule: dict[str, Any], after: datetime, until: datetime, limit: int = 200) -> list[datetime]:
    """Run times (UTC) strictly after `after` and up to `until`."""
    tz = zone(rule["timezone"])
    out: list[datetime] = []
    if rule["kind"] == "once":
        local = datetime.fromisoformat(rule["run_at_local"])
        t = localize(local.date(), local.time(), tz).astimezone(UTC)
        return [t] if after < t <= until else []
    at = parse_hhmm(rule["time"])
    day = after.astimezone(tz).date()
    end_day = until.astimezone(tz).date()
    while day <= end_day and len(out) < limit:
        if rule["kind"] == "daily" or day.weekday() in rule.get("days", []):
            t = localize(day, at, tz).astimezone(UTC)
            if after < t <= until:
                out.append(t)
        day += timedelta(days=1)
    return out


def next_run(rule: dict[str, Any], after: datetime) -> datetime | None:
    found = occurrences(rule, after, after + timedelta(days=400), limit=1)
    return found[0] if found else None


def describe(rule: dict[str, Any]) -> str:
    at = "UTC" if rule.get("timezone") in ("UTC", "Etc/UTC") else "当地"
    if rule["kind"] == "once":
        return f"一次性 · {at} {rule['run_at_local'].replace('T', ' ')}"
    if rule["kind"] == "daily":
        return f"每天 · {at} {rule['time']}"
    return f"每周 {'、'.join(WEEKDAYS_ZH[d] for d in rule['days'])} · {at} {rule['time']}"


def when_payload(t: datetime | None, tz_name: str) -> dict[str, Any] | None:
    """One instant shown three ways: UTC (stored), plan-local, Beijing."""
    if not t:
        return None
    tz = zone(tz_name)
    return {
        "utc": t.astimezone(UTC).isoformat(),
        "local": t.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
        "local_tz": tz_name,
        "local_weekday": WEEKDAYS_ZH[t.astimezone(tz).weekday()],
        "bjt": t.astimezone(BJT).strftime("%Y-%m-%d %H:%M"),
    }


def due_decision(next_at: datetime, now: datetime) -> str:
    """'wait' (not yet due), 'run' (due, maybe slightly late) or 'missed' (too late; record and skip)."""
    if next_at > now:
        return "wait"
    return "run" if now - next_at <= MISSED_GRACE else "missed"
