param([switch]$Open)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:SJ_HOME = Join-Path $PSScriptRoot 'data'
$env:SJ_PORT = '18280'
$env:SJ_ENGINE_PORT = '18281'
$env:PYTHONUTF8='1'
$env:LANGCHAIN_TRACING_V2='false'
$env:LANGSMITH_TRACING='false'
$url = 'http://127.0.0.1:18280/'
function Test-StudioReady {
    try {return (Invoke-RestMethod -Uri ($url+'api/health') -TimeoutSec 4).ready -eq $true}
    catch {return $false}
}
# The local language model is optional. Never install models or call a remote provider.
$ollama = Get-Command ollama.exe -ErrorAction SilentlyContinue
if ($ollama -and $env:SJ_SKIP_OLLAMA -ne '1') {
    try {
        Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 | Out-Null
    } catch {
        try {
            $env:OLLAMA_HOST='127.0.0.1:11434'
            Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden
        } catch {Write-Warning 'Ollama unavailable. Manual script editing is still available.'}
    }
}
if (!(Test-StudioReady)) {
    $ports=Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 18280,18281 }
    if ($ports) {throw 'Port 18280/18281 is occupied. Check the local instance or run Stop.cmd first.'}
    $py=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (!(Test-Path -LiteralPath $py)) {
        python -m venv .venv
    }
    & $py -c "from importlib.util import find_spec;import sys;sys.exit(int(not all(find_spec(n) for n in 'fastapi numpy PIL imageio_ffmpeg uvicorn httpx pytest langgraph langchain_core langgraph.checkpoint.sqlite'.split())))"
    if ($LASTEXITCODE) {
        & $py -m pip install -r engine/requirements.txt
        if ($LASTEXITCODE) {throw 'Python install failed'}
    }
    if (!(Test-Path -LiteralPath 'target/shijing.jar')) {
        mvn -B -ntp package
        if ($LASTEXITCODE){throw 'Java build failed'}
    }
    $env:SJ_TOKEN=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')
    New-Item -Path $env:SJ_HOME -ItemType Directory -Force | Out-Null
    $java=(Get-Command java.exe -ErrorAction Stop).Source
    $worker=Start-Process -FilePath $py -ArgumentList '-m uvicorn engine.api:app --port 18281 --host 127.0.0.1 --no-access-log' -WindowStyle Hidden -WorkingDirectory $PSScriptRoot -PassThru -RedirectStandardOutput data/engine.log -RedirectStandardError data/engine.err.log
    $backend=Start-Process -FilePath $java -ArgumentList '-Dfile.encoding=UTF-8 -jar target/shijing.jar' -WindowStyle Hidden -WorkingDirectory $PSScriptRoot -PassThru -RedirectStandardOutput data/studio.log -RedirectStandardError data/studio.err.log
    @{backend=$backend.Id;worker=$worker.Id} | ConvertTo-Json | Set-Content -Path data/process.json -Encoding ascii
    Write-Host 'Starting Shijing Studio ...'
    for($i=0; $i -lt 35; $i++){
        Start-Sleep -Seconds 1
        if(Test-StudioReady){break}
        if($backend.HasExited -or $worker.HasExited){break}
    }
    if(!(Test-StudioReady)){throw 'Startup failed. Check data/*.log, then run Stop.cmd before restarting.'}
}
Write-Host "Shijing Studio ready: $url"
if($Open){Start-Process -FilePath $url}
