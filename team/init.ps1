param([switch]$Interview)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$folder=if($Interview){'.runtime/interview'}else{'.runtime'}
if(!(Test-Path "$folder/team.env")){
    New-Item -ItemType Directory -Force -Path $folder|Out-Null
    $user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
    icacls $folder /inheritance:r /grant:r "${user}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' |Out-Null
    if($LASTEXITCODE){throw 'Cannot protect credential folder'}
    $rng=[System.Security.Cryptography.RandomNumberGenerator]::Create()
    $settings=foreach($key in 'MYSQL_PASSWORD','DB_ROOT','S3_PASS','REDIS_PASS','SJ_TOKEN','OPS_PASS','OWNER_PASS','EDITOR_PASS','REVIEW_PASS'){
        $bytes=New-Object byte[] 24
        $rng.GetBytes($bytes)
        $key+'='+[BitConverter]::ToString($bytes).Replace('-','').ToLower()
    }
    $settings|Set-Content -LiteralPath "$folder/team.env" -Encoding ascii
    $settings|Where-Object {$_ -match '^(OWNER|OPS|EDITOR|REVIEW)_'} |ForEach-Object {
        $_.Replace('REVIEW_PASS','reviewer').Replace('_PASS','').ToLower()
    }|Set-Content "$folder/first-login.txt" -Encoding ascii
}
