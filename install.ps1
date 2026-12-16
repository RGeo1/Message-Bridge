# Feishu Dev Bridge one-command installer (Windows).
#   irm https://raw.githubusercontent.com/RGeo1/Message-Bridge/main/install.ps1 | iex
$ErrorActionPreference = "Stop"
$repo = "RGeo1/Message-Bridge"
$state = Join-Path $env:LOCALAPPDATA "feishu-dev-bridge"
$venv = Join-Path $state "venv"
$vpy = Join-Path $venv "Scripts\python.exe"
$fb = Join-Path $venv "Scripts\feishu-bridge.exe"

function Check-LastExit($label) {
    if ($LASTEXITCODE -ne 0) {
        Write-Host "$label 失败（exit $LASTEXITCODE）" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) {
    Write-Host "未找到 Python。请先安装 Python 3.14+：https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}
& $python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 14) else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "需要 Python 3.14+，当前版本不满足。" -ForegroundColor Red
    exit 1
}

Write-Host "安装到 $venv" -ForegroundColor Cyan
if (-not (Test-Path $vpy)) {
    & $python -m venv $venv
    Check-LastExit "创建虚拟环境"
}

& $vpy -m pip install --upgrade pip
Check-LastExit "升级 pip"
$installed = $false
try {
    $release = Invoke-RestMethod -UseBasicParsing "https://api.github.com/repos/$repo/releases/latest"
    $asset = $release.assets | Where-Object { $_.name -like "*.whl" } | Select-Object -First 1
    if ($asset) {
        $wheel = Join-Path $env:TEMP $asset.name
        Write-Host "安装最新 Release：$($asset.name)" -ForegroundColor Cyan
        Invoke-WebRequest -UseBasicParsing $asset.browser_download_url -OutFile $wheel
        & $vpy -m pip install --force-reinstall $wheel
        Check-LastExit "安装 feishu-bridge"
        $installed = $true
    }
} catch {
    Write-Host "无法获取最新 Release，改用 main 源码安装。" -ForegroundColor Yellow
}
if (-not $installed) {
    $zip = Join-Path $env:TEMP "feishu-bridge-main.zip"
    $src = Join-Path $env:TEMP "feishu-bridge-main"
    Invoke-WebRequest -UseBasicParsing "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile $zip
    if (Test-Path $src) { Remove-Item $src -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $src -Force
    & $vpy -m pip install --force-reinstall (Join-Path $src "Message-Bridge-main")
    Check-LastExit "安装 feishu-bridge"
}

if (-not (Test-Path $fb)) {
    Write-Host "安装失败：未找到 $fb" -ForegroundColor Red
    exit 1
}
Write-Host ""
Write-Host "安装完成，开始初始化。" -ForegroundColor Green
Write-Host "以后使用：$fb" -ForegroundColor Cyan
& $fb init
exit $LASTEXITCODE
