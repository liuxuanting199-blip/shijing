$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if(!(Test-Path data/process.json)){return}
$state=Get-Content data/process.json -Raw | ConvertFrom-Json
$processes=Get-CimInstance Win32_Process
$java=$processes|Where-Object {$_.ProcessId -eq $state.backend -and $_.Name -eq "java.exe" -and $_.CommandLine -like '*-jar target/shijing.jar*'}
$worker=$processes|Where-Object {$_.ProcessId -eq $state.worker -and $_.ExecutablePath -eq (Join-Path $PSScriptRoot '.venv\Scripts\python.exe') -and $_.CommandLine -like '*uvicorn engine.api:app*'}
if($java){Stop-Process -Id $java.ProcessId -Force}
if($worker){
    $child=$processes | Where-Object {$_.ParentProcessId -eq $state.worker -and $_.Name -eq 'python.exe' -and $_.CommandLine -like '*uvicorn engine.api:app*'}
    if($child){Stop-Process -Id $child.ProcessId -Force}
    Stop-Process -Id $worker.ProcessId -Force -ErrorAction SilentlyContinue
}
Write-Host 'Stopped local Shijing Studio.'
