# -*- mode: python ; coding: utf-8 -*-
"""Windows 单目录打包。模型由 FunASR 使用本机缓存或首次下载。"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
datas = [
    (str(root / "assets"), "assets"),
    (str(root / "voxflow" / "text" / "app_rules.yaml"), "voxflow/text"),
]
binaries = []
hiddenimports = ["pystray._win32"]

# FunASR 会动态注册模型并读取 Python 源码。PyTorch 自带的 hook 收集其 CUDA 库。
for package in ("imageio_ffmpeg", "funasr", "customtkinter", "jieba"):
    files, libs, modules = collect_all(package)
    if package == "imageio_ffmpeg" and not any(Path(src).suffix.lower() == ".exe" for src, _ in files + libs):
        raise SystemExit("未找到要随程序分发的 FFmpeg，请先安装 requirements.txt 中的 imageio-ffmpeg。")
    datas.extend(files)
    binaries.extend(libs)
    hiddenimports.extend(modules)

a = Analysis(
    [str(root / "run.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "IPython", "notebook", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoxFlow",
    upx=False,
    console=False,
    icon=str(root / "assets" / "voxflow.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="VoxFlow",
)
