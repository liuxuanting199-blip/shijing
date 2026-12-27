param([switch]$Open,[switch]$Stop,[switch]$Rebuild)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8='1'
$env:SJ_TEAM_PORT='18480'
$env:SJ_METRICS_PORT='18490'
$env:SJ_CLOUD='mock'
foreach ($var in 'SJ_WAN_KEY','SJ_HAILUO_KEY','SJ_KLING_ACCESS','SJ_KLING_SECRET','SJ_VIDU_KEY','SJ_ARK_KEY') {
    [Environment]::SetEnvironmentVariable($var,$null,'Process')
}
$compose=@('compose','-p','sj-interview','-f','compose.yaml','-f','compose.interview.yaml','--env-file','.runtime/interview/team.env')
if ($Stop) {
    if (Test-Path .runtime/interview/team.env) { docker @compose stop }
    return
}
& ./init.ps1 -Interview
$running=$false
try {
    docker info --format '{{.ServerVersion}}' 2>$null
    $running=($LASTEXITCODE -eq 0)
} catch {}
if (!$running) {
    docker desktop start
    if ($LASTEXITCODE) {throw 'Start Docker Desktop first.'}
}
if ($Rebuild -or !(Test-Path target/team.jar)){
    mvn -ntp -B package
    if ($LASTEXITCODE) {throw 'Maven package failed'}
}
if ($Rebuild -or !(Test-Path .runtime/interview/initialized-v1)){
    docker @compose build studio engine
    if ($LASTEXITCODE) {throw 'Image build failed'}
}
docker @compose up -d --pull never
if ($LASTEXITCODE) {throw 'Demo startup failed'}
$url='http://127.0.0.1:18480/'
$ready=$false
for ($i=0;$i -lt 70;$i++) {
    try {if ((Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3).StatusCode -eq 200){$ready=$true;break}}catch{}
    Start-Sleep 2
}
if (!$ready){throw 'Demo startup timed out'}
if (!(Test-Path .runtime/interview/initialized-v1)){
    python tests/interview.py
    if ($LASTEXITCODE){throw 'Sample creation failed. Check Ollama and run again.'}
}
Write-Host "Interview studio $url"
Write-Host "Local user credentials $PSScriptRoot\.runtime\interview\first-login.txt"
if ($Open) {Start-Process -FilePath $url}
