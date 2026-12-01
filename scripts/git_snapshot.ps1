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

# 未設定 user.name/email 時用一次性 -c，不改動 git config（否則 snapshot 會假成功）
$name = git config user.name 2>$null
$email = git config user.email 2>$null
if ([string]::IsNullOrWhiteSpace($name) -or [string]::IsNullOrWhiteSpace($email)) {
    git -c user.name="FFXIV-UI-SET snapshot" -c user.email="snapshot@local" commit -m $Message
} else {
    git commit -m $Message
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: snapshot commit 失敗，沒有可用還原點。"
    exit 1
}
Write-Host "已建立還原點："
git log -1 --oneline
Write-Host ""
Write-Host "還原指令範例："
Write-Host "  git restore ."
Write-Host "  git checkout HEAD -- ffxiv-hud-uiscale/ffxiv_hud_uiscale.py"