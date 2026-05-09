from __future__ import annotations

import datetime
import json
from pathlib import Path

_STATS_DIR = Path(__file__).parent.parent / "data" / "stats"


def _today_path() -> Path:
    return _STATS_DIR / f"{datetime.date.today()}.json"


def add_session(duration_s: float) -> dict:
    """录音成功后调用，累加今日时长，返回最新统计。"""
    _STATS_DIR.mkdir(parents=True, exist_ok=True)
    p = _today_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        data = {"sessions": 0, "total_seconds": 0.0}
    data["sessions"] = data.get("sessions", 0) + 1
    data["total_seconds"] = data.get("total_seconds", 0.0) + duration_s
    p.write_text(json.dumps(data), encoding="utf-8")
    return data


def today() -> dict:
    """返回今日统计，文件不存在时返回零值。"""
    try:
        return json.loads(_today_path().read_text(encoding="utf-8"))
    except Exception:
        return {"sessions": 0, "total_seconds": 0.0}


def fmt_duration(total_seconds: float) -> str:
    """把秒数格式化为 '4m 32s' 或 '45s'。"""
    s = int(total_seconds)
    m, s = divmod(s, 60)
    return f"{m}m {s}s" if m else f"{s}s"
