"""VoxFlow 启动入口。"""
import ctypes
import ctypes.wintypes
import os
import sys


# ── 单实例守卫（防止重复启动） ─────────────────────────────────────────────────
def _single_instance_guard() -> None:
    """
    用 Windows 命名互斥量确保只有一个实例运行。
    若检测到已有实例，则将其窗口置前并退出当前进程。
    """
    _MUTEX_NAME = "Global\\VoxFlow_SingleInstance_Mutex"
    mutex = ctypes.windll.kernel32.CreateMutexW(None, True, _MUTEX_NAME)
    last_err = ctypes.windll.kernel32.GetLastError()
    ERROR_ALREADY_EXISTS = 183

    if last_err == ERROR_ALREADY_EXISTS:
        # 已有实例运行：写信号文件通知其显示窗口（轮询方案，绕开跨进程 Tk API）
        import pathlib
        signal_file = pathlib.Path(__file__).parent / "data" / ".show_signal"
        signal_file.parent.mkdir(exist_ok=True)
        signal_file.touch()
        sys.exit(0)

    # 首个实例：保持 mutex 句柄（不 CloseHandle），直到进程退出自动释放
    # 将句柄存入全局防止被 GC
    _single_instance_guard._mutex = mutex


_single_instance_guard()

# ── 崩溃日志（pythonw.exe 无控制台时写文件）────────────────────────────────
def _setup_crash_log() -> None:
    log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voxflow_crash.log")
    import builtins, io, traceback as tb

    class _CrashHook:
        def __init__(self, path):
            self._path = path
        def write(self, s):
            if s.strip():
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(s)
        def flush(self): pass

    hook = _CrashHook(log_path)
    if sys.stderr is None or not hasattr(sys.stderr, 'write'):
        sys.stderr = hook
    # write unhandled exceptions to log file
    import traceback, datetime
    def _excepthook(exc_type, exc_value, exc_tb):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] CRASH\n")
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
    sys.excepthook = _excepthook

_setup_crash_log()

# ── 预载 cuBLAS DLL（Windows，ctranslate2 GPU 推理依赖）──────────────────────
def _preload_cuda_libs() -> None:
    """
    ctranslate2 内部用 LoadLibraryA("cublas64_12.dll") 按文件名查找，
    必须把包含该 DLL 的目录加入 PATH，os.add_dll_directory 对此无效。
    打包模式：DLL 已复制到 _internal/，PyInstaller 会把 _internal/ 加入 PATH。
    开发模式：从 nvidia-cublas-cu12 包的 bin/ 目录中加载。
    """
    import glob

    if getattr(sys, "frozen", False):
        # 打包版：DLL 放在 _MEIPASS（_internal/），PyInstaller 自动处理 PATH
        return

    # 开发版：找 site-packages 下所有 nvidia/*/bin 并加入 PATH
    venv_root  = os.path.dirname(os.path.dirname(sys.executable))
    site_pkgs  = os.path.join(venv_root, "Lib", "site-packages")
    added = False
    for bin_dir in glob.glob(os.path.join(site_pkgs, "nvidia", "*", "bin")):
        if os.path.isdir(bin_dir):
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
            try:
                os.add_dll_directory(bin_dir)
            except OSError:
                pass
            added = True
    if added:
        # 立即按名称加载，使模块已注册到进程 DLL 表
        for name in ("cublas64_12.dll", "cublasLt64_12.dll"):
            try:
                ctypes.CDLL(name)
            except OSError:
                pass

_preload_cuda_libs()

from voxflow.main import main  # noqa: E402

if __name__ == "__main__":
    main()
