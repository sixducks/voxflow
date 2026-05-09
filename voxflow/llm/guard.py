from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

# 答题格式模式：模型把 Prompt 当成问题来回答
_ANSWER_PATTERNS = [
    # 已有：开头的常见客套/确认词
    re.compile(r"^(好的|当然|是的|没问题|明白|收到)[，,！!]?[\s\n]"),
    re.compile(r"^(Sure|Yes|Of course|Certainly|Got it)[,!.]?\s", re.I),
    re.compile(r"^以下是.*[：:]"),          # 放宽：不再强制要求换行
    # 新增：以"根据/已为/针对/您好"等开头的服务性回复
    re.compile(r"^(根据您|根据你|已为您|已为你|您好|针对您|针对你)"),
    re.compile(r"^(这是整理|这是修正|整理(后的)?结果|修正(后的)?结果)"),
    # 新增：结尾出现的客套语（整体回退）
    re.compile(r"(希望.{0,10}帮助|如有.{0,10}修改|是否.{0,10}需要|有什么.{0,10}问题)[。！？]?\s*$"),
]

MAX_EXPANSION = 1.35   # 润色结果不能比原文长超过 35%
_COVERAGE_THRESHOLD = 0.35  # 同音字批量纠错时字符集差异较大，从 0.45 放宽到 0.35


class LLMGuard:
    """检测 LLM 输出是否合理，防止模型答题/幻觉/过度扩写。"""

    def validate(self, raw: str, polished: str) -> str:
        """若润色结果通过验证返回 polished，否则回退 raw。"""
        return self.validate_with_reason(raw, polished)[0]

    def validate_with_reason(self, raw: str, polished: str) -> tuple[str, str]:
        """
        返回 (result_text, reason)。
        reason 为空字符串表示通过；否则是回退原因描述。
        """
        if not polished:
            return raw, "空输出"

        # 1. 答题格式检测
        for pat in _ANSWER_PATTERNS:
            if pat.search(polished):
                log.debug("LLM guard: 答题格式，回退原文")
                return raw, "答题格式"

        # 2. 过度扩写检测
        if len(raw) > 5 and len(polished) > len(raw) * MAX_EXPANSION:
            log.debug("LLM guard: 输出过长 (%d→%d)，回退原文", len(raw), len(polished))
            return raw, f"过度扩写({len(raw)}→{len(polished)})"

        # 3. 词汇覆盖率检测（基于唯一字符集，适用于中文）
        # 用 set 而非 Counter：重复词汇去重是 LLM 的合理行为，不应计入分母
        # 阈值 0.45：允许同义替换/删填充词，同时仍能拦截完全跑题的幻觉输出
        if len(raw) >= 10:
            raw_chars = set(raw.replace(" ", ""))
            coverage  = sum(1 for c in raw_chars if c in polished) / max(len(raw_chars), 1)
            if coverage < _COVERAGE_THRESHOLD:
                log.debug("LLM guard: 覆盖率过低 (%.2f)，回退原文", coverage)
                return raw, f"覆盖率低({coverage:.0%})"

        return polished, ""
