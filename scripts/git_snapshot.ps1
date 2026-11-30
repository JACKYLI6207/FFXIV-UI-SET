# 修改 HUD 工具前執行，建立可 git restore 的還原點
param(
    [Parameter(Mandatory = $false)]
    [string]$Message = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".git")) {
    Write-Host "尚未初始化 git，正在 git init..."
    git init
}

if ([string]::IsNullOrWhiteSpace($Message)) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm"
    $Message = "snapshot: before change $ts"
}

git add -A
$status = git status --porcelain
if (-not $status) {
    Write-Host "工作區乾淨，略過提交。"
    git log -1 --oneline
    exit 0
}

git commit -m $Message
Write-Host "已建立還原點："
git log -1 --oneline
Write-Host ""
Write-Host "還原指令範例："
Write-Host "  git restore ."
Write-Host "  git checkout HEAD -- ffxiv-hud-uiscale/ffxiv_hud_uiscale.py"