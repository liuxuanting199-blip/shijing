param([switch]$Open,[switch]$Cloud,[switch]$Simulation)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
& ./init.ps1
if($Simulation -and $Cloud){throw 'Choose one mode'}
$env:SJ_CLOUD=if($Cloud){'on'}elseif($Simulation){'mock'}else{'off'}
$models=@{WAN=@('SJ_WAN_KEY','DASHSCOPE_API_KEY');HAILUO=@('SJ_HAILUO_KEY','MINIMAX_API_KEY');KLING=@('SJ_KLING_ACCESS','KLING_ACCESS_KEY');VIDU=@('SJ_VIDU_KEY','VIDU_API_KEY');SEEDANCE=@('SJ_ARK_KEY','ARK_API_KEY')}
$env:SJ_KLING_SECRET=if($Cloud){$env:KLING_SECRET_KEY}else{''}
$enabled=0
foreach($m in $models.Keys){
    $pair=$models[$m]
    $secret=if($Cloud){[Environment]::GetEnvironmentVariable($pair[1])}else{''}
    $price=[Environment]::GetEnvironmentVariable($m+'_FEN')
    if(!$secret -or ($m -eq 'KLING' -and !$env:SJ_KLING_SECRET) -or $price -notmatch '^[1-9][0-9]{0,4}$'){
        $secret=''
        [Environment]::SetEnvironmentVariable($m+'_FEN','0')
    }else{$enabled++}
    [Environment]::SetEnvironmentVariable($pair[0],$secret)
}
if($Cloud -and !$enabled){throw 'Configure a provider key and positive per-job price in fen'}
mvn -ntp -B package
if($LASTEXITCODE){throw 'Maven build failed'}
docker compose --env-file .runtime/team.env build studio engine
if($LASTEXITCODE){throw 'Container build failed'}
docker compose --env-file .runtime/team.env up -d --pull never
if($LASTEXITCODE){throw 'Start failed'}
$port=if($env:SJ_TEAM_PORT){$env:SJ_TEAM_PORT}else{'18380'}
$url="http://127.0.0.1:$port/"
for($n=0;$n -lt 45;$n++){
    try{
        if((Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3).StatusCode -eq 200){
            Write-Host "Team studio: $url"
            Write-Host "Initial credentials: $PSScriptRoot\.runtime\first-login.txt"
            if($Open){Start-Process -FilePath $url}
            return
        }
    }catch{}
    Start-Sleep 2
}
throw 'Open docker compose logs for details'
