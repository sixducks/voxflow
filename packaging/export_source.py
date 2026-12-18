"""
VoxFlow 源码导出工具
将项目打包为可分发的 zip，自动去除个人信息（API Key、历史记录、本地路径等）。
用法：双击运行，或 python packaging/export_source.py
"""

import zipfile
from datetime import datetime
from pathlib import Path

# ── 路径 ─────────────────────────────────────────────────────────────────────
_HERE    = Path(__file__).parent          # packaging/
_ROOT    = _HERE.parent                   # 项目根目录
_OUT_ZIP = _HERE / f"VoxFlow_source_{datetime.now().strftime('%Y%m%d')}.zip"

# ── 需要包含的顶层条目（相对于项目根目录）──────────────────────────────────
_INCLUDE = [
    "voxflow",
    "assets",
    "setup",
    "VoxFlow.bat",
    "VoxFlow_debug.bat",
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


def _should_exclude(path: Path) -> bool:
    return bool(_EXCLUDE_NAMES.intersection(path.parts)) or path.suffix in _EXCLUDE_SUFFIXES


def _collect_files() -> list[tuple[Path, str]]:
    """返回 [(绝对路径, zip 内路径)] 列表。"""
    files: list[tuple[Path, str]] = []
    for entry in _INCLUDE:
        src = _ROOT / entry
        if not src.exists():
            print(f"  [跳过] 不存在: {src}")
            continue
        for path in (src,) if src.is_file() else src.rglob("*"):
            rel = path.relative_to(_ROOT)
            if path.is_file() and not _should_exclude(rel):
                files.append((path, rel.as_posix()))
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

        # 只使用随源码维护的配置示例，避免导出本机设置。
        zf.write(_ROOT / "config.yaml.example", "config.yaml")

    total = len(files) + 1  # +1 for config.yaml
    size_mb = _OUT_ZIP.stat().st_size / 1024 / 1024
    print(f"完成：共 {total} 个文件，{size_mb:.1f} MB")
    print(f"输出：{_OUT_ZIP}")
    input("\n按 Enter 退出...")


if __name__ == "__main__":
    main()
