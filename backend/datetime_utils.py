"""统一时间序列化。

数据库中的历史时间使用 naive UTC 保存。接口必须显式携带 UTC 标记，
否则浏览器会把它误解析为本地时间，造成固定时区偏移。
"""

from datetime import datetime, timezone


def isoformat_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")
