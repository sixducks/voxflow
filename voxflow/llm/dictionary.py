from __future__ import annotations

import difflib
import json
import logging
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

_DICT_PATH = Path(__file__).parent.parent.parent / "data" / "dictionary.json"
_lock = threading.Lock()

# ── 停用词 / 标点 ─────────────────────────────────────────────────────────────
_STOPWORDS = frozenset(
    "的 了 是 在 我 你 他 她 它 们 吗 呢 啊 哦 嗯 吧 呀 哈 嘛 "
    "这 那 有 没 不 也 都 就 还 会 要 能 可以 和 与 或 但 而 "
    "个 些 里 上 下 中 大 小 很 太 更 最 把 被 让 给 对 从 到".split()
)
_PUNCT_RE = re.compile(r'^[\s\W\d_，。！？、；：\u201c\u201d\u2018\u2019【】《》（）\x2d\u2013\u2014…·.!?,;:\'"()\[\]{}]+$')


# ── 拼音相似度 ────────────────────────────────────────────────────────────────

@lru_cache(maxsize=4096)
def _to_pinyin(word: str) -> str:
    """将中文词转为拼音字符串（无声调），结果缓存。"""
    try:
        from pypinyin import lazy_pinyin, Style
        return "".join(lazy_pinyin(word, style=Style.NORMAL))
    except Exception:
        return ""


def _pinyin_similarity(a: str, b: str) -> float:
    """
    比较两个中文词/短语的拼音相似度（忽略声调），返回 0.0~1.0。
    将拼音拼接为字符串后做字符级比对，这样 yin/ying 等近音会得到高相似度。
    """
    py_a = _to_pinyin(a)
    py_b = _to_pinyin(b)
    if not py_a or not py_b:
        return 0.0
    return difflib.SequenceMatcher(None, py_a, py_b).ratio()


# ── 数据读写 ──────────────────────────────────────────────────────────────────

def _load() -> dict:
    try:
        return json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"entries": [], "candidates": {}}


def _save(data: dict) -> None:
    _DICT_PATH.parent.mkdir(parents=True, exist_ok=True)
    _DICT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 核心：从 ASR/LLM diff 中学习 ─────────────────────────────────────────────

def learn_from_diff(raw: str, polished: str, min_freq: int = 2) -> None:
    """
    对比 ASR 原文与润色结果，用词级 diff + 拼音过滤提取 ASR 同音错字。
    候选词出现 min_freq 次后升级为正式词条。
    """
    if raw == polished or not raw.strip() or not polished.strip():
        return

    # 后台执行，不阻塞录音流程
    threading.Thread(
        target=_learn_worker,
        args=(raw, polished, min_freq),
        daemon=True,
    ).start()


def _extract_replacements(raw: str, polished: str, _jieba=None) -> list[tuple[str, str, float]]:
    """
    从 raw/polished 对中提取同音错字替换对。
    返回 [(wrong, correct, pinyin_similarity), ...]
    _jieba: 可选，传入已导入的 jieba 模块以避免重复 import 开销。
    """
    if _jieba is None:
        import jieba as _jieba

    raw_words = _jieba.lcut(raw)
    pol_words = _jieba.lcut(polished)

    matcher = difflib.SequenceMatcher(None, raw_words, pol_words, autojunk=False)
    results: list[tuple[str, str, float]] = []

    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op != "replace":
            continue

        wrong   = "".join(raw_words[i1:i2]).strip()
        correct = "".join(pol_words[j1:j2]).strip()

        # 剥离首尾标点（jieba 可能把标点和汉字分到同一个 replace 块）
        wrong   = wrong.strip('，。！？、；：""''·…,!?;: ')
        correct = correct.strip('，。！？、；：""''·…,!?;: ')

        if not wrong or not correct or wrong == correct:
            continue

        # 过滤 1: 长度
        if len(wrong) < 2 or len(correct) < 2:
            continue
        if len(wrong) > 8 or len(correct) > 8:
            continue

        # 过滤 2: 长度比
        ratio = len(correct) / len(wrong)
        if ratio > 2.0 or ratio < 0.5:
            continue

        # 过滤 3: 纯标点/数字
        if _PUNCT_RE.match(wrong) or _PUNCT_RE.match(correct):
            continue

        # 过滤 4: 停用词
        if wrong in _STOPWORDS or correct in _STOPWORDS:
            continue

        # 过滤 5: 拼音相似度（核心）
        sim = _pinyin_similarity(wrong, correct)
        if sim < 0.6:
            continue

        results.append((wrong, correct, sim))

    return results


def _learn_worker(raw: str, polished: str, min_freq: int) -> None:
    try:
        import jieba
        # 将已有词典条目注入 jieba，提高分词准确度
        try:
            for entry in _load().get("entries", []):
                jieba.suggest_freq(entry["correct"], tune=True)
        except Exception:
            pass

        replacements = [(w, c) for w, c, _ in _extract_replacements(raw, polished, _jieba=jieba)]
        if replacements:
            _update_candidates(replacements, min_freq)

    except Exception:
        log.exception("词典学习异常")


def _update_candidates(replacements: list[tuple[str, str]], min_freq: int) -> None:
    with _lock:
        data = _load()
        candidates: dict = data.setdefault("candidates", {})
        entries: list    = data.setdefault("entries", [])

        existing_wrongs = {e["wrong"] for e in entries}

        for wrong, correct in replacements:
            if wrong in existing_wrongs:
                continue

            if wrong in candidates:
                prev = candidates[wrong]
                prev["count"] += 1
                # 如果新的 correct 拼音更接近 wrong，更新 correct
                old_sim = _pinyin_similarity(wrong, prev["correct"])
                new_sim = _pinyin_similarity(wrong, correct)
                if new_sim > old_sim:
                    prev["correct"] = correct
            else:
                candidates[wrong] = {"correct": correct, "count": 1}

            # 达到阈值，升级为正式词条
            if candidates[wrong]["count"] >= min_freq:
                final_correct = candidates[wrong]["correct"]
                entries.append({"wrong": wrong, "correct": final_correct})
                del candidates[wrong]
                existing_wrongs.add(wrong)
                log.info("新词条入词典: %r → %r", wrong, final_correct)

        _save(data)


# ── 批量挖掘 ──────────────────────────────────────────────────────────────────

def batch_mine(history: list[dict],
               from_index: int = 0,
               progress_cb=None) -> dict:
    """
    对历史记录做批量词典挖掘（增量：从 from_index 开始）。
    返回 {
        "analyzed": int,          -- 分析的条目数
        "pairs": [(wrong, correct, sim), ...],  -- 挖掘到的候选对
        "new_watermark": int,     -- 新的水位线
    }
    不直接入库——由 UI 审核确认后调用 add_entry。
    """
    import jieba
    # 预热 pypinyin（首次 import 会加载词典，约 0.3s）
    try:
        from pypinyin import lazy_pinyin, Style  # noqa: F401
    except ImportError:
        pass

    # 注入已有词典
    data = _load()
    try:
        for entry in data.get("entries", []):
            jieba.suggest_freq(entry["correct"], tune=True)
    except Exception:
        pass

    existing_wrongs = {e["wrong"] for e in data.get("entries", [])}

    # 批量开始前清空拼音缓存，确保本轮使用干净缓存
    _to_pinyin.cache_clear()

    # 用 dict 聚合：(wrong, correct) → {count, max_sim}
    pair_agg: dict[tuple[str, str], dict] = {}
    analyzed = 0

    items_to_scan = history[from_index:] if from_index > 0 else history
    total = len(items_to_scan)
    _progress_step = max(total // 20, 50)  # 每 5% 或至少 50 条汇报一次

    for idx, item in enumerate(items_to_scan):
        if not item.get("polished"):
            continue
        raw = item.get("raw", "")
        text = item.get("text", "")
        if not raw or not text or raw == text:
            continue

        analyzed += 1
        try:
            for wrong, correct, sim in _extract_replacements(raw, text, _jieba=jieba):
                if wrong in existing_wrongs:
                    continue
                key = (wrong, correct)
                if key not in pair_agg:
                    pair_agg[key] = {"count": 0, "sim": sim}
                pair_agg[key]["count"] += 1
                pair_agg[key]["sim"] = max(pair_agg[key]["sim"], sim)
        except Exception:
            log.debug("批量挖掘条目 %d 失败", idx)

        if progress_cb and (idx + 1) % _progress_step == 0:
            progress_cb(idx + 1, total)

    if progress_cb:
        progress_cb(total, total)

    # 按频次降序 + 相似度降序排列
    pairs = [
        (w, c, agg["sim"], agg["count"])
        for (w, c), agg in sorted(
            pair_agg.items(),
            key=lambda x: (-x[1]["count"], -x[1]["sim"]),
        )
    ]

    return {
        "analyzed": analyzed,
        "pairs": pairs,  # [(wrong, correct, sim, count), ...]
        "new_watermark": len(history),
    }


def get_mine_watermark() -> int:
    """返回上次批量挖掘的水位线。"""
    data = _load()
    return data.get("mine_watermark", 0)


def set_mine_watermark(index: int) -> None:
    """更新批量挖掘水位线。"""
    with _lock:
        data = _load()
        data["mine_watermark"] = index
        _save(data)


# ── 公开 API ──────────────────────────────────────────────────────────────────

def get_initial_prompt() -> Optional[str]:
    """返回用于注入 ASR initial_prompt 的词汇字符串。"""
    try:
        data = _load()
        entries = data.get("entries", [])
        if not entries:
            return None
        terms = "、".join(e["correct"] for e in entries[:50])
        return f"以下是常见词汇：{terms}"
    except Exception:
        return None


def get_all_entries() -> list[dict]:
    return _load().get("entries", [])


def add_entry(wrong: str, correct: str) -> None:
    with _lock:
        data = _load()
        entries = data.setdefault("entries", [])
        if not any(e["wrong"] == wrong for e in entries):
            entries.append({"wrong": wrong, "correct": correct})
            _save(data)


def delete_entry(wrong: str) -> None:
    with _lock:
        data = _load()
        data["entries"] = [e for e in data.get("entries", []) if e["wrong"] != wrong]
        _save(data)


def export_csv() -> str:
    """返回 CSV 字符串，供 UI 保存到文件。"""
    entries = get_all_entries()
    lines = ["识别错误,正确写法"]
    lines += [f"{e['wrong']},{e['correct']}" for e in entries]
    return "\n".join(lines)
