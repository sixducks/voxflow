from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import yaml

if TYPE_CHECKING:
    from ..output.context import AppContext

log = logging.getLogger(__name__)

_ROOT = Path(__file__).parent.parent.parent
_REPLACEMENTS_PATH = _ROOT / "data" / "replacements.json"
_APP_RULES_PATH = Path(__file__).parent / "app_rules.yaml"
_lock = threading.Lock()

# ASCII → 中文标点（仅在 punct=zh 的场景使用）
_PUNCT_MAP = str.maketrans({
    ",": "，",
    "?": "？",
    "!": "！",
    ":": "：",
    ";": "；",
    "(": "（",
    ")": "）",
})
# 句号单独处理：不替换数字之间的小数点（如 3.14）
_DOT_RE = re.compile(r"(?<!\d)\.(?!\d)")

# 幻觉/垃圾字符过滤：模型在静音边界或低置信度时偶尔输出的特殊符号
# □■▪ 方块类、♪♫ 音符类、U+FFFD 替换字符、零宽空格等
_HALLUCINATION_CHARS = re.compile(
    r"[�"
    r"■-◿"
    r"♠-♯"
    r"​‌‍﻿"
    r"]+"
)

# app_rules.yaml 缺失时的内置兜底规则
_DEFAULT_RULES = [
    {"name": "聊天 / 即时通讯", "apps": "weixin, xiezuo", "punct": "zh", "strip_period": True},
    {"name": "代码 / 编辑器", "apps": "claude, code, studio, devenv, pycharm, idea",
     "punct": "keep", "strip_period": False},
    {"name": "默认", "apps": "default", "punct": "zh", "strip_period": False},
]


def _to_zh_punct(text: str) -> str:
    text = text.translate(_PUNCT_MAP)
    text = _DOT_RE.sub("。", text)
    return text


class TextPostProcessor:
    """
    SenseVoice 输出后的确定性后处理（无 LLM、无网络）：
      1. 过滤幻觉/垃圾字符；
      2. 全局查找替换（用户维护的 错→对 表，data/replacements.json）；
      3. 按当前 app 应用标点策略（zh 转中文标点 / keep 原样保留 / 可选去句号）。

    取代旧的 LLM 润色 + 替换词典子系统：确定性、零延迟、不改变原意。
    """

    def __init__(self, config) -> None:
        self._config = config
        self._replacements: list[tuple[str, str]] = []
        self._app_rules: list[dict] = []
        self.reload()

    def reload(self) -> None:
        """重新加载替换表与 app 规则（UI 改动后调用）。"""
        self._replacements = _load_replacement_pairs()
        self._app_rules = _load_app_rules()

    # ── 规则匹配 ──────────────────────────────────────────────────────────
    def _match_rule(self, app_name: str) -> dict:
        app = (app_name or "").lower()
        for rule in self._app_rules:
            apps = rule.get("apps", "")
            if apps.strip().lower() == "default":
                continue
            keywords = [k.strip().lower() for k in apps.split(",") if k.strip()]
            if any(kw in app for kw in keywords):
                return rule
        for rule in self._app_rules:
            if rule.get("apps", "").strip().lower() == "default":
                return rule
        return {"punct": "zh", "strip_period": False}

    # ── 主流程 ────────────────────────────────────────────────────────────
    def process(self, text: str, ctx: "Optional[AppContext]" = None) -> str:
        if not text:
            return text

        # 1. 幻觉/垃圾字符
        text = _HALLUCINATION_CHARS.sub("", text)

        # 2. 查找替换（专有名词、口头禅、固定缩写等）
        for wrong, correct in self._replacements:
            if wrong:
                text = text.replace(wrong, correct)

        # 3. 按 app 的标点策略
        rule = self._match_rule(ctx.app_name if ctx else "")
        if rule.get("punct", "zh") == "zh":
            text = _to_zh_punct(text)
            if rule.get("strip_period"):
                text = text.replace("。", "")
        # punct == "keep"：保留 ASCII 标点不转换（代码/英文场景）

        return text.strip()


# ── 替换表读写（供 UI 调用）──────────────────────────────────────────────────

def _load_replacement_pairs() -> list[tuple[str, str]]:
    return [(e.get("wrong", ""), e.get("correct", "")) for e in get_replacements()]


def get_replacements() -> list[dict]:
    """返回 [{"wrong":..., "correct":...}, ...]。"""
    try:
        data = json.loads(_REPLACEMENTS_PATH.read_text(encoding="utf-8"))
        return data.get("entries", [])
    except Exception:
        return []


def _save_replacements(entries: list[dict]) -> None:
    _REPLACEMENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    _REPLACEMENTS_PATH.write_text(
        json.dumps({"entries": entries}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def add_replacement(wrong: str, correct: str) -> None:
    wrong, correct = wrong.strip(), correct.strip()
    if not wrong:
        return
    with _lock:
        entries = get_replacements()
        for e in entries:
            if e.get("wrong") == wrong:
                e["correct"] = correct
                break
        else:
            entries.append({"wrong": wrong, "correct": correct})
        _save_replacements(entries)


def delete_replacement(wrong: str) -> None:
    with _lock:
        entries = [e for e in get_replacements() if e.get("wrong") != wrong]
        _save_replacements(entries)


def export_csv() -> str:
    lines = ["识别错误,正确写法"]
    lines += [f"{e.get('wrong','')},{e.get('correct','')}" for e in get_replacements()]
    return "\n".join(lines)


def _load_app_rules() -> list[dict]:
    try:
        data = yaml.safe_load(_APP_RULES_PATH.read_text(encoding="utf-8"))
        rules = data.get("rules", []) if isinstance(data, dict) else []
        return rules or _DEFAULT_RULES
    except Exception:
        return _DEFAULT_RULES
