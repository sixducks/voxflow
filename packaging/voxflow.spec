# -*- mode: python ; coding: utf-8 -*-
# VoxFlow -- PyInstaller packaging spec
# Location: packaging\voxflow.spec
# Run via:  packaging\build.bat  (double-click)

import os, glob
from PyInstaller.utils.hooks import collect_all

block_cipher = None

# SPECPATH is the directory that contains this spec file (i.e. packaging\).
# The project root is one level up.
_ROOT = os.path.dirname(SPECPATH)   # e.g. E:\Demo\voxflow

# ── collect packages that ship native DLLs or data files ─────────────────────
ct2_datas,   ct2_bins,   ct2_hiddens   = collect_all('ctranslate2')
fw_datas,    fw_bins,    fw_hiddens    = collect_all('faster_whisper')
ctk_datas,   ctk_bins,   ctk_hiddens   = collect_all('customtkinter')
jieba_datas, jieba_bins, jieba_hiddens = collect_all('jieba')
iio_datas,   iio_bins,   iio_hiddens   = collect_all('imageio_ffmpeg')
# sounddevice is a single-file module -- collect_all does not apply to it

# ── NVIDIA CUDA DLLs（来自 nvidia-cublas-cu12 等包）──────────────────────────
# ctranslate2 用 LoadLibraryA("cublas64_12.dll") 查找，DLL 需在 PATH 里。
# PyInstaller 会把 _internal/ 加入 PATH，所以把 DLL 放到 _internal/ 根目录。
import sys as _sys
_venv   = os.path.dirname(os.path.dirname(_sys.executable))
_site   = os.path.join(_venv, "Lib", "site-packages")
_nvidia_bins = []
for _dll_path in glob.glob(os.path.join(_site, "nvidia", "*", "bin", "*.dll")):
    _nvidia_bins.append((_dll_path, "."))   # "." = 放在 _internal/ 根目录

# ── Analysis ──────────────────────────────────────────────────────────────────
a = Analysis(
    [os.path.join(_ROOT, 'run.py')],
    pathex=[_ROOT],
    binaries=(
        ct2_bins + fw_bins + ctk_bins + jieba_bins + iio_bins + _nvidia_bins
    ),
    datas=(
        ct2_datas + fw_datas + ctk_datas + jieba_datas + iio_datas
        + [
            (os.path.join(_ROOT, 'assets'),  'assets'),
            (os.path.join(_ROOT, 'prompts'), 'prompts'),
        ]
    ),
    hiddenimports=(
        ct2_hiddens + fw_hiddens + ctk_hiddens + jieba_hiddens + iio_hiddens
        + [
            'sounddevice', '_sounddevice',
            'win32api', 'win32con', 'win32gui', 'win32process',
            'win32security', 'win32timezone', 'pywintypes', 'winerror',
            'pkg_resources.py2_warn',
        ]
    ),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'IPython', 'notebook', 'pytest'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VoxFlow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # keep UPX off -- CUDA DLLs are not UPX-compatible
    console=False,      # no black console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(_ROOT, 'assets', 'voxflow.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='VoxFlow',     # output folder: dist\VoxFlow\
)
