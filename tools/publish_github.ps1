# Публикует проект на GitHub: создаёт открытый репозиторий и заливает main.
#
#   $env:GITHUB_TOKEN = "ghp_..."      # classic token со scope repo
#   powershell -ExecutionPolicy Bypass -File tools\publish_github.ps1
#
# Токен нигде не сохраняется: после push remote переключается на обычный https-адрес.

param(
    [string]$Token = $env:GITHUB_TOKEN,
    [string]$RepoName = "OrionDrivers",
    [string]$Description = "Офлайн-пакет WHQL-драйверов для USB-LAN и USB Wi-Fi адаптеров (Windows 10/11)"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not $Token) {
    Write-Host "Нужен GitHub-токен." -ForegroundColor Yellow
    Write-Host "Создайте classic token со scope 'repo': https://github.com/settings/tokens"
    Write-Host 'Затем: $env:GITHUB_TOKEN = "ghp_..."; tools\publish_github.ps1'
    exit 1
}

$headers = @{
    Authorization = "Bearer $Token"
    "User-Agent"  = "OrionDrivers-publisher"
    Accept        = "application/vnd.github+json"
}

$me = Invoke-RestMethod -Uri "https://api.github.com/user" -Headers $headers
Write-Host "Аккаунт: $($me.login)"

$body = @{
    name        = $RepoName
    description = $Description
    private     = $false
    has_issues  = $true
    has_wiki    = $false
} | ConvertTo-Json

$repoUrl = "https://github.com/$($me.login)/$RepoName"
try {
    $repo = Invoke-RestMethod -Method Post -Uri "https://api.github.com/user/repos" `
        -Headers $headers -Body $body -ContentType "application/json"
    Write-Host "Репозиторий создан: $($repo.html_url)" -ForegroundColor Green
} catch {
    if ($_.Exception.Response.StatusCode.value__ -eq 422) {
        Write-Host "Репозиторий уже существует — обновляю его." -ForegroundColor Yellow
    } else {
        throw
    }
}

if (-not (Test-Path (Join-Path $root ".git"))) {
    git init -b main | Out-Null
}
git config user.name "OrionLab"
git config user.email "orionlabapp@users.noreply.github.com"
git add -A
git commit -m "OrionDrivers v1.0.0: офлайн-пакет WHQL-драйверов для USB-LAN и USB Wi-Fi" 2>$null

$pushUrl = "https://$($me.login):$Token@github.com/$($me.login)/$RepoName.git"
git remote remove origin 2>$null
git remote add origin $pushUrl
git push -u origin main
git remote set-url origin "$repoUrl.git"

Write-Host ""
Write-Host "Готово: $repoUrl" -ForegroundColor Green
