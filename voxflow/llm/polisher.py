from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

import yaml

from .context import AppContext
from .guard import LLMGuard

log = logging.getLogger(__name__)

_PROMPTS_PATH = Path(__file__).parent.parent.parent / "prompts" / "app_prompts.yaml"
_MIN_LEN = 8    # 太短的文本不需要润色

# 剥离 Qwen3 思维链标签（以防 enable_thinking 参数不生效时的兜底）
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


class LLMPolisher:
    """
    LLM 后置润色。使用 openai SDK + 可配置 base_url，
    兼容 Groq / OpenAI / 任意 OpenAI 协议端点。
    """

    def __init__(self, config) -> None:
        self._config = config
        self._guard = LLMGuard()
        self._client = None
        self._rules: list[dict] = []
        self._load_prompts()
        self._init_client()

    # ── 初始化 ────────────────────────────────────────────────────────────

    def _init_client(self) -> None:
        if not self._config.llm_api_key:
            return
        try:
            import httpx
            from openai import OpenAI
            self._client = OpenAI(
                api_key=self._config.llm_api_key,
                base_url=self._config.llm_base_url,
                max_retries=0,                          # 失败立即回退原文，不等退避重试
                timeout=httpx.Timeout(
                    connect=4.0,                        # TCP 连接超时
                    read=self._config.llm_timeout_s,    # 等待响应超时
                    write=4.0,
                    pool=4.0,
                ),
            )
            log.info("LLM 客户端已初始化 [%s]", self._config.llm_base_url)
        except Exception:
            log.exception("LLM 客户端初始化失败")

    def _load_prompts(self) -> None:
        try:
            data = yaml.safe_load(_PROMPTS_PATH.read_text(encoding="utf-8"))
            self._rules = data.get("rules", [])
            log.debug("已加载 %d 条 Prompt 规则", len(self._rules))
        except Exception:
            log.exception("加载 Prompt 规则失败，将使用空规则")
            self._rules = []

    def reload_prompts(self) -> None:
        """UI 修改规则后调用，热重载不重启。"""
        self._load_prompts()

    def save_rule(self, idx: int, new_prompt: str) -> None:
        """更新第 idx 条规则的 prompt，同时写回 app_prompts.yaml 持久化。"""
        if not (0 <= idx < len(self._rules)):
            log.warning("save_rule: 索引 %d 越界（共 %d 条规则）", idx, len(self._rules))
            return
        self._rules[idx]["prompt"] = new_prompt
        self._save_prompts()

    def update_rule(self, idx: int, name: str, icon: str, apps: str, prompt: str) -> None:
        """更新第 idx 条规则的全部字段并持久化。"""
        if not (0 <= idx < len(self._rules)):
            log.warning("update_rule: 索引 %d 越界", idx)
            return
        self._rules[idx].update({"name": name, "icon": icon, "apps": apps, "prompt": prompt})
        self._save_prompts()

    def add_rule(self, name: str, icon: str, apps: str, prompt: str) -> None:
        """在 default 规则之前插入新规则并持久化。"""
        new_rule = {"name": name, "icon": icon, "apps": apps, "prompt": prompt}
        insert_pos = len(self._rules)
        for i, r in enumerate(self._rules):
            if r.get("apps", "").strip().lower() == "default":
                insert_pos = i
                break
        self._rules.insert(insert_pos, new_rule)
        self._save_prompts()
        log.info("新增规则 %r，当前共 %d 条", name, len(self._rules))

    def delete_rule(self, idx: int) -> None:
        """删除第 idx 条规则并持久化。"""
        if not (0 <= idx < len(self._rules)):
            log.warning("delete_rule: 索引 %d 越界", idx)
            return
        removed = self._rules.pop(idx)
        self._save_prompts()
        log.info("已删除规则 %r", removed.get("name", idx))

    def _save_prompts(self) -> None:
        """将当前 _rules 序列化并写回 app_prompts.yaml。"""
        try:
            header = (
                "# VoxFlow 上下文感知 Prompt 规则\n"
                "# 每条规则按顺序匹配，命中第一条后停止。\n"
                "# \"default\" 规则兜底，始终放最后。\n"
                "# apps: 逗号分隔的进程名关键词（不区分大小写），留空或 \"default\" 表示兜底。\n\n"
            )
            body = yaml.dump(
                {"rules": self._rules},
                allow_unicode=True,
                default_flow_style=False,
                sort_keys=False,
                indent=2,
            )
            _PROMPTS_PATH.write_text(header + body, encoding="utf-8")
            log.info("Prompt 规则已写回 %s（%d 条）", _PROMPTS_PATH.name, len(self._rules))
        except Exception:
            log.exception("写回 Prompt 规则失败")

    def reload_client(self, config) -> None:
        """UI 更改 API 配置后调用。"""
        self._config = config
        self._client = None
        self._init_client()

    # ── Prompt 选择 ───────────────────────────────────────────────────────

    def _select_prompt(self, ctx: AppContext) -> str:
        app = ctx.app_name.lower()
        for rule in self._rules:
            apps_str = rule.get("apps", "")
            # 跳过 default 和内部系统规则（以 _ 开头，如 _report）
            if apps_str.strip().lower() == "default":
                continue
            if apps_str.strip().startswith("_"):
                continue
            keywords = [k.strip().lower() for k in apps_str.split(",") if k.strip()]
            if any(kw in app for kw in keywords):
                return rule["prompt"]
        return self._select_default_prompt()

    def _select_default_prompt(self) -> str:
        """无匹配规则时返回 default 规则的 prompt；无 default 则用硬编码兜底。"""
        for rule in self._rules:
            if rule.get("apps", "").strip().lower() == "default":
                return rule["prompt"]
        return "修正以下转录文字的错别字和标点，直接输出：\n\n{text}"

    # ── 分流预检 ──────────────────────────────────────────────────────────

    def _needs_polish(self, text: str, asr_logprob: float) -> tuple[bool, str]:
        """
        返回 (需要润色, 原因)。
        False = 可跳过 LLM；True = 必须进 LLM。

        判断顺序：
        1. 词典命中：文本含已知错误词 → 必须润色（即使 ASR 很置信）
        2. ASR 置信度低于阈值 → 必须润色
        3. 其他情况 → 可跳过
        """
        threshold = self._config.asr_confidence_threshold
        if threshold >= 0:          # -1.0 表示禁用分流
            return True, "分流已禁用"

        # 1. 词典命中优先级最高
        try:
            from .dictionary import get_all_entries
            for entry in get_all_entries():
                if entry["wrong"] in text:
                    return True, f"词典命中:{entry['wrong']}"
        except Exception:
            pass

        # 2. ASR 置信度检查
        if asr_logprob < threshold:
            return True, f"低置信度({asr_logprob:.2f}<{threshold})"

        return False, "高置信度"

    # ── 润色 ─────────────────────────────────────────────────────────────

    def polish(self, raw: str, ctx: Optional[AppContext] = None,
               asr_logprob: float = -1.0) -> str:
        """对 raw 文本进行润色，返回结果文本。"""
        return self.polish_with_diag(raw, ctx, asr_logprob)[0]

    def polish_with_diag(self, raw: str, ctx: Optional[AppContext] = None,
                         asr_logprob: float = -1.0) -> tuple[str, dict]:
        """
        对 raw 文本进行润色，同时返回诊断信息字典：
          llm_ms       — LLM API 调用耗时（毫秒），0 表示未调用
          guard_reason — Guard 回退原因，空字符串表示通过或未触发
          skipped      — True 表示跳过润色（含分流跳过）
          skip_reason  — 跳过原因（"高置信度" / "配置未启用" / …）
          model        — 实际使用的模型名称
        """
        import time
        diag: dict = {
            "llm_ms": 0, "guard_reason": "", "skipped": False,
            "skip_reason": "", "model": self._config.llm_model,
        }

        if not self._config.llm_enabled or not self._client:
            diag["skipped"] = True
            diag["skip_reason"] = "配置未启用"
            return raw, diag
        if len(raw.strip()) < _MIN_LEN:
            diag["skipped"] = True
            diag["skip_reason"] = "文本过短"
            return raw, diag

        # 分流预检：高置信度且无词典错误 → 跳过 LLM
        needs, reason = self._needs_polish(raw, asr_logprob)
        if not needs:
            diag["skipped"] = True
            diag["skip_reason"] = reason
            log.debug("跳过润色（%s）: %r", reason, raw[:30])
            return raw, diag

        prompt_template = self._select_prompt(ctx) if ctx else self._select_default_prompt()

        try:
            system_prompt, user_content = _split_prompt(prompt_template, raw,
                                                          self._config.llm_model)
            t0 = time.perf_counter()
            resp = self._client.chat.completions.create(
                model=self._config.llm_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_content},
                ],
                temperature=0,
                max_tokens=max(int(len(raw) * 1.8), 64),
            )
            diag["llm_ms"] = int((time.perf_counter() - t0) * 1000)

            content = resp.choices[0].message.content
            if not content:
                log.warning("LLM 返回空内容（content=null），使用原文")
                diag["guard_reason"] = "空输出"
                return raw, diag
            result = _THINK_RE.sub("", content).strip()

            validated, reason = self._guard.validate_with_reason(raw, result)
            diag["guard_reason"] = reason
            log.debug("润色: %r → %r (guard=%r)", raw[:30], validated[:30], reason)
            return validated, diag

        except Exception as e:
            log.warning("LLM 润色失败（%s），使用原文", e)
            diag["guard_reason"] = f"请求失败"
            return raw, diag

    # ── 日报摘要 ─────────────────────────────────────────────────────────

    def _select_report_prompt(self) -> str:
        """返回 apps=_report 的 prompt 模板。"""
        for rule in self._rules:
            if rule.get("apps", "").strip().lower() == "_report":
                return rule["prompt"]
        return ("请将以下语音输入内容总结为一份简洁的日报，按主题归类，"
                "用 Markdown 格式输出。\n\n{text}")

    def summarize(self, text: str, max_tokens: int = 2048) -> str:
        """
        调用 LLM 生成日报摘要。绕过 guard（摘要本身就是改写，不适用覆盖率检测）。
        返回摘要文本，失败返回错误信息。
        """
        if not self._client:
            return "❌ LLM 未配置，请先在设置中填写 API Key"

        prompt_template = self._select_report_prompt()
        system_prompt, user_content = _split_prompt(prompt_template, text,
                                                     self._config.llm_model)
        try:
            import httpx as _httpx
            resp = self._client.chat.completions.create(
                model=self._config.llm_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_content},
                ],
                temperature=0.3,
                max_tokens=max_tokens,
                timeout=_httpx.Timeout(connect=4.0, read=120.0, write=4.0, pool=4.0),
            )
            content = resp.choices[0].message.content
            if not content:
                return "❌ LLM 返回空内容"
            return _THINK_RE.sub("", content).strip()
        except Exception as e:
            log.warning("日报生成失败: %s", e)
            return f"❌ 请求失败：{str(e)[:200]}"

    @property
    def is_available(self) -> bool:
        return self._client is not None and self._config.llm_enabled

    @property
    def rules(self) -> list[dict]:
        """返回规则列表的浅拷贝（列表是新对象，但各 dict 共享引用）。
        直接修改 dict 字段不会触发持久化，请使用 save_rule/update_rule。"""
        return list(self._rules)


# ── 模块级辅助函数 ────────────────────────────────────────────────────────────

def _split_prompt(template: str, text: str, model: str = "") -> tuple[str, str]:
    """
    将 prompt 模板拆为 (system_prompt, user_content)。
    对 Qwen 系列模型追加 /no_think 软指令，禁用思维链输出。
    """
    if "{text}" in template:
        system_part = template[: template.index("{text}")].rstrip()
    else:
        system_part = template.strip()

    # 仅对 Qwen 模型注入 /no_think（其他模型无此指令，注入无意义）
    if "qwen" in model.lower() and "/no_think" not in system_part:
        system_part = system_part + "\n/no_think"

    # 用 --- 边界包裹原文，让 LLM 明确识别它是"待处理数据"而非对它的指令
    user_content = f"---\n{text}\n---"
    return system_part, user_content
