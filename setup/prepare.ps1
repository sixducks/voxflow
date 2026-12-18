param([switch]$Cpu)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$cache = Join-Path $root '.voxflow-runtime'
$python = Join-Path $root '.venv\Scripts\python.exe'
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'

function Test-VoxPython([string]$Path, [switch]$Existing) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $versions = if ($Existing) { 'sys.version_info >= (3, 10)' } else { 'sys.version_info[:2] in ((3, 11), (3, 12))' }
    try {
        & $Path -I -c "import sys, struct, tkinter, venv, ensurepip; sys.exit(not (struct.calcsize('P') == 8 and $versions))" 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Get-VoxPython {
    # 优先使用完整的本机 Python，跳过会唤起 Microsoft Store 的执行别名。
    foreach ($version in '3.11', '3.12') {
        foreach ($hive in 'HKCU:', 'HKLM:') {
            $key = Get-Item -LiteralPath "$hive\Software\Python\PythonCore\$version\InstallPath" -ErrorAction SilentlyContinue
            if ($key -and $key.GetValue('')) {
                $candidate = Join-Path $key.GetValue('') 'python.exe'
                if (Test-VoxPython $candidate) { return $candidate }
            }
        }
    }
    $command = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command -and $command.Source -notlike '*\WindowsApps\*' -and (Test-VoxPython $command.Source)) {
        return $command.Source
    }

    # 固定 Astral 发行包及 SHA-256。校验成功之前不解压、不执行。
    $runtime = Join-Path $cache 'python\python.exe'
    $ready = Join-Path $cache 'python-3.11.18.ready'
    if ((Test-Path -LiteralPath $ready) -and (Test-VoxPython $runtime)) { return $runtime }
    $url = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.11.18%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
    $sha256 = '6d08094757f2f7a0dc7bd6f64bdbd4cab2210c4ba203344cd496b1d506c0379e'
    $archive = Join-Path $cache 'python.tar.gz'
    Write-Host '正在为 VoxFlow 下载 Python 3.11，约 25 MB。'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive -TimeoutSec 300
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $sha256) {
        throw 'Python 下载文件校验失败，已停止安装。请检查网络后重试。'
    }
    & "$env:SystemRoot\System32\tar.exe" -xf $archive -C $cache
    if ($LASTEXITCODE -ne 0 -or -not (Test-VoxPython $runtime)) {
        throw 'Python 解压或验证失败。请检查磁盘空间，或按 README 手动安装 Python 3.11。'
    }
    [IO.File]::WriteAllText($ready, $sha256)
    Remove-Item -LiteralPath $archive
    return $runtime
}

$lock = $null
try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'VoxFlow 需要 64 位 Windows。' }
    [IO.Directory]::CreateDirectory($cache) | Out-Null
    try {
        $lock = [IO.File]::Open((Join-Path $cache 'install.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch [IO.IOException] {
        throw '无法锁定安装目录。如果另一个窗口正在安装，请等待它完成。'
    }

    if (-not (Test-VoxPython $python -Existing) -or -not (Test-Path -LiteralPath $pythonw)) {
        $base = Get-VoxPython
        Write-Host '正在创建 VoxFlow 的 Python 环境。'
        & $base -I -m venv '.venv'
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $pythonw)) {
            throw '无法创建 .venv。请确认项目目录可写，并检查上面的错误。'
        }
    }

    $options = @()
    if ($Cpu) { $options += '--cpu' }
    & $python -I -X utf8 "$PSScriptRoot\dependencies.py" @options
    if ($LASTEXITCODE -ne 0) { throw '环境准备未完成。解决上面的错误后，再次双击 VoxFlow.bat 即可重试。' }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
}
