"""
VoxFlow 源码导出工具
将项目打包为可分发的 zip，自动去除个人信息（API Key、历史记录、本地路径等）。
用法：双击运行，或 python packaging/export_source.py
"""

import shutil
import zipfile
from datetime import datetime
from pathlib import Path

# ── 路径 ─────────────────────────────────────────────────────────────────────
_HERE    = Path(__file__).parent          # packaging/
_ROOT    = _HERE.parent                   # 项目根目录
_OUT_DIR = _HERE                          # zip 输出到 packaging/
_OUT_ZIP = _OUT_DIR / f"VoxFlow_source_{datetime.now().strftime('%Y%m%d')}.zip"

# ── 需要包含的顶层条目（相对于项目根目录）──────────────────────────────────
_INCLUDE = [
    "voxflow",
    "prompts",
    "assets",
    "run.py",
    "requirements.txt",
]

# ── 排除规则（任意层级，匹配文件/目录名或后缀）──────────────────────────────
_EXCLUDE_NAMES = {
    "__pycache__", ".venv", "venv",
    "data", "logs",
    ".git", ".idea", ".vscode",
    "packaging",
}
_EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".pyd"}

# ── 干净的默认 config.yaml（无 API Key、无个人路径）──────────────────────────
_DEFAULT_CONFIG = """\
hotkey: ctrl+alt+space
hotkey_mode: ptt
hybrid_threshold_ms: 500
model_size: large-v3-turbo
device: cuda
compute_type: int8_float16
language: zh
beam_size: 3
vad_filter: true
rms_threshold: 0.003
llm_enabled: false
llm_base_url: https://api.openai.com/v1
llm_api_key: ""
llm_model: gpt-4o-mini
llm_timeout_s: 10
llm_max_context_tokens: 8192
llm_profiles: []
llm_active_profile: ""
asr_confidence_threshold: -0.15
dictionary_learning: true
dictionary_min_freq: 2
output_mode: clipboard
sample_rate: 16000
input_device: null
overlay_enabled: true
speech_bubble_enabled: true
float_btn_enabled: false
float_btn_x: -1
float_btn_y: -1
float_btn_image: ""
float_btn_image_rec: ""
float_btn_images: []
"""


def _should_exclude(path: Path) -> bool:
    for part in path.parts:
        if part in _EXCLUDE_NAMES:
            return True
    if path.suffix in _EXCLUDE_SUFFIXES:
        return True
    return False


def _collect_files() -> list[tuple[Path, str]]:
    """返回 [(绝对路径, zip 内路径)] 列表。"""
    files: list[tuple[Path, str]] = []
    for entry in _INCLUDE:
        src = _ROOT / entry
        if not src.exists():
            print(f"  [跳过] 不存在: {src}")
            continue
        if src.is_file():
            rel = src.relative_to(_ROOT)
            if not _should_exclude(rel):
                files.append((src, str(rel)))
        else:
            for f in src.rglob("*"):
                if f.is_file():
                    rel = f.relative_to(_ROOT)
                    if not _should_exclude(rel):
                        files.append((f, str(rel)))
    return files


def main():
    print(f"VoxFlow 源码导出")
    print(f"  来源: {_ROOT}")
    print(f"  输出: {_OUT_ZIP}")
    print()

    files = _collect_files()

    with zipfile.ZipFile(_OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 写入源码文件
        for abs_path, arc_name in files:
            zf.write(abs_path, arc_name)

        # 写入干净的默认 config.yaml（覆盖原始 config.yaml）
        zf.writestr("config.yaml", _DEFAULT_CONFIG)

    total = len(files) + 1  # +1 for config.yaml
    size_mb = _OUT_ZIP.stat().st_size / 1024 / 1024
    print(f"完成：共 {total} 个文件，{size_mb:.1f} MB")
    print(f"输出：{_OUT_ZIP}")
    input("\n按 Enter 退出...")


if __name__ == "__main__":
    main()
