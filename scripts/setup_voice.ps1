<#
.SYNOPSIS
    Windows 下准备「离线本地语音」环境（whisper.cpp + piper）。
.DESCRIPTION
    薄包装：实际逻辑在跨平台的 scripts/setup_voice.py。优先用仓库 .venv 的 Python。
    参数原样透传，例如：pwsh scripts/setup_voice.ps1 -- --whisper-model small --force
.EXAMPLE
    pwsh scripts/setup_voice.ps1
#>

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$script = Join-Path $PSScriptRoot 'setup_voice.py'

$venvPy = Join-Path $repoRoot '.venv\Scripts\python.exe'
if (Test-Path $venvPy) { $py = $venvPy }
else {
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $py) { $py = (Get-Command py -ErrorAction SilentlyContinue).Source }
}
if (-not $py) { throw '未找到 Python。请先安装 Python 或创建 .venv。' }

& $py $script @args
exit $LASTEXITCODE
