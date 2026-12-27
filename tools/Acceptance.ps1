param([string]$EnginePython = '.venv/Scripts/python.exe')
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$EnginePython=(Resolve-Path -LiteralPath $EnginePython).Path
if(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue|Where-Object {$_.LocalPort -in 19280,19281}) {throw 'Stop other test instance first'}
if(!(Test-Path target/shijing.jar)){throw 'Run mvn package first'}
$py=$null
$j=$null
try{
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$env:SJ_TOKEN=[guid]::NewGuid().ToString('N')
$env:SJ_HOME=Join-Path $root 'trial'
$env:SJ_PORT='19280'
$env:SJ_ENGINE_PORT='19281'
$env:PYTHONUTF8='1'
$env:LANGSMITH_TRACING='false'
$env:LANGCHAIN_TRACING_V2='false'
New-Item -ItemType Directory -Path $env:SJ_HOME -Force|Out-Null
$py=Start-Process -FilePath $EnginePython -ArgumentList '-m uvicorn engine.api:app --host 127.0.0.1 --port 19281 --no-access-log' -WindowStyle Hidden -WorkingDirectory $root -RedirectStandardOutput trial/py.log -RedirectStandardError trial/py.err -PassThru
$j=Start-Process -FilePath (Get-Command java.exe).Source -ArgumentList '-Dfile.encoding=UTF-8 -jar target/shijing.jar' -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput trial/app.log -RedirectStandardError trial/app.err -PassThru
@{worker=$py.Id;backend=$j.Id}|ConvertTo-Json|Set-Content trial/ids.json
for($i=0;$i -lt 40;$i++){
    Start-Sleep -Seconds 1
    if($py.HasExited -or $j.HasExited){throw 'Test instance startup failed. See trial logs.'}
    try{if((Invoke-RestMethod http://127.0.0.1:19280/api/health -TimeoutSec 3).ready){break}}catch{}
}
Invoke-RestMethod http://127.0.0.1:19280/api/health -TimeoutSec 5|ConvertTo-Json

& $EnginePython -X utf8 tools/catalog_test.py
if($LASTEXITCODE){throw 'Catalog API regression'}
& $EnginePython -X utf8 tools/verify.py --isolated
if($LASTEXITCODE){throw 'Media regression'}
python -X utf8 tools/browser_test.py --isolated
if($LASTEXITCODE){throw 'Editor regression'}
python -X utf8 tools/agent_browser_test.py
if($LASTEXITCODE){throw 'Agent regression'}
Write-Host 'ALL ACCEPTANCE SUITES PASSED'
}finally{
    if($j -and !$j.HasExited){$j.Kill();$j.WaitForExit()}
    if($py -and !$py.HasExited){
        $children=Get-CimInstance Win32_Process -Filter "ParentProcessId=$($py.Id)"|Where-Object {$_.Name -eq 'python.exe' -and $_.CommandLine -like '*uvicorn engine.api:app*19281*'}
        if($children){Stop-Process -Id $children.ProcessId -Force -ErrorAction SilentlyContinue}
        if(!$py.HasExited){$py.Kill()}
    }
}