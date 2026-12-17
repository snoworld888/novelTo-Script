# start-manju.ps1 — 漫剧全链路一键启动
# 串联：DramaClaw(镜像/适配/网关) + novelTo-Script 后端(:8010)/前端(:5199) + GPU 路由(:9988) 就绪校验
# 用法:
#   powershell -ExecutionPolicy Bypass -File C:\08code\FengJiahao123project\scripts\start-manju.ps1
#   加 -ToImage      : 起完后经 broker 切到图像引擎(出图用)
#   加 -SkipDrama    : 不拉起 DramaClaw(已在跑时省时)
#   加 -Mode image   : 同 -ToImage 效果(llm/video/release 亦可)

param(
    [switch]$ToImage,
    [switch]$SkipDrama,
    [ValidateSet("", "image", "video", "llm", "release", "status")]
    [string]$Mode = ""
)

$ErrorActionPreference = "Continue"
try {
    & chcp.com 65001 > $null 2>&1
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $OutputEncoding = [Text.Encoding]::UTF8
} catch { }
$Wsl         = "Ubuntu-24.04"
$DramaStart  = "C:\08code\DramaClaw\scripts\start-dramaclaw.ps1"
$SwitchEng   = "C:\08code\DramaClaw\scripts\switch-engine.ps1"
$RepoScripts = "C:\08code\FengJiahao123project\ensure_services.sh"

function Row($name, $url) {
    try {
        $c = (Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 15).StatusCode
    } catch { $c = "FAIL" }
    $col = if ($c -eq 200) { "Green" } else { "Red" }
    Write-Host ("   {0,-16} {1,-46} => {2}" -f $name, $url, $c) -ForegroundColor $col
}

Write-Host "==== [1/4] DramaClaw ====" -ForegroundColor Cyan
if ($SkipDrama) {
    Write-Host "   skip (-SkipDrama)" -ForegroundColor DarkGray
} elseif (Test-Path $DramaStart) {
    & powershell -ExecutionPolicy Bypass -File $DramaStart
} else {
    Write-Host "   WARN: 找不到 $DramaStart" -ForegroundColor Yellow
}

Write-Host "==== [2/4] novelTo-Script 服务 (WSL systemd) ====" -ForegroundColor Cyan
wsl.exe -d $Wsl -u root -- systemctl is-active --quiet novel-script-backend
if ($LASTEXITCODE -ne 0) {
    Write-Host "   启动 backend..." -ForegroundColor Yellow
    wsl.exe -d $Wsl -u root -- systemctl start novel-script-backend
}
wsl.exe -d $Wsl -u root -- systemctl is-active --quiet novel-script-frontend
if ($LASTEXITCODE -ne 0) {
    Write-Host "   启动 frontend..." -ForegroundColor Yellow
    wsl.exe -d $Wsl -u root -- systemctl start novel-script-frontend
}
if (Test-Path $RepoScripts) {
    wsl.exe -d $Wsl -- bash $RepoScripts 2>&1 | Out-Null
}
Write-Host "   backend/frontend ensured" -ForegroundColor Green

Write-Host "==== [3/4] GPU 引擎 ====" -ForegroundColor Cyan
$want = if ($Mode) { $Mode } elseif ($ToImage) { "image" } else { "" }
if ($want) {
    if (Test-Path $SwitchEng) {
        & powershell -ExecutionPolicy Bypass -File $SwitchEng -Mode $want
    } else { Write-Host "   WARN: 找不到 $SwitchEng" -ForegroundColor Yellow }
} else {
    Write-Host "   不切换引擎(加 -ToImage 或 -Mode image 切到出图)。当前 broker 状态：" -ForegroundColor DarkGray
    if (Test-Path $SwitchEng) { & powershell -ExecutionPolicy Bypass -File $SwitchEng -Mode status }
}

Write-Host "==== [4/4] 就绪总表 ====" -ForegroundColor Cyan
Row "App 后端"   "http://127.0.0.1:8010/api/health"
Row "App 前端"   "http://127.0.0.1:5199/"
Row "Drama Web"  "http://127.0.0.1:8080/"
Row "Drama API"  "http://127.0.0.1:8780/api/v1/config"
Row "GPU Broker" "http://127.0.0.1:9988/status"
Row "Gateway"    "http://127.0.0.1:3010/api/status"
Row "Adapter"    "http://127.0.0.1:8790/health"

Write-Host ""
Write-Host "完成。开发用：http://localhost:5199  |  DramaClaw：http://localhost:8080" -ForegroundColor Green
Write-Host "出图前记得：-ToImage 切图像引擎；LLM 转换时切回 -Mode llm（单卡互斥，经 broker，勿绕过）。" -ForegroundColor DarkGray
