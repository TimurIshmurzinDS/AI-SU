param([Parameter(Mandatory=$true)][int]$InitialProcessId,
      [Parameter(Mandatory=$true)][string]$Plan,
      [Parameter(Mandatory=$true)][string]$Adapter,
      [int]$MaxRetries=2)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $projectRoot
$planPath=Join-Path $projectRoot $Plan
$adapterPath=Join-Path $projectRoot $Adapter
$folder=Split-Path $planPath -Parent
$planHash=(Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash
$adapterHash=(Get-FileHash -LiteralPath $adapterPath -Algorithm SHA256).Hash
$initial=Get-Process -Id $InitialProcessId -ErrorAction SilentlyContinue
if($initial){Wait-Process -Id $InitialProcessId -ErrorAction SilentlyContinue}
for($attempt=1;$attempt -le $MaxRetries;$attempt++){
  if((Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash -ne $planHash -or
     (Get-FileHash -LiteralPath $adapterPath -Algorithm SHA256).Hash -ne $adapterHash){throw 'Pinned plan or adapter changed; refusing automatic retry'}
  $requests=(Get-Content -LiteralPath $planPath -Raw -Encoding UTF8|ConvertFrom-Json).requests
  $missing=@($requests|Where-Object{-not(Test-Path -LiteralPath (Join-Path $folder ('raw/'+$_.id+'.json.proof.json')))})
  if($missing.Count -eq 0){break}
  $stamp=[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffff')
  @{attempt=$attempt;pending=$missing.Count;at=$stamp;plan_sha256=$planHash;adapter_sha256=$adapterHash}|ConvertTo-Json -Compress|Add-Content -LiteralPath (Join-Path $folder 'retry-supervisor.jsonl') -Encoding UTF8
  & node.exe $adapterPath --plan $planPath 1>> (Join-Path $folder ('retry-'+$stamp+'.log')) 2>> (Join-Path $folder ('retry-'+$stamp+'.stderr.log'))
}
& (Join-Path $projectRoot '.venv/Scripts/python.exe') (Join-Path $projectRoot 'scripts/verify_persona_corrective_raw.py') 1>> (Join-Path $folder 'retry-verification.log')
