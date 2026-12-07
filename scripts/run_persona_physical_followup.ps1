param([string]$DependencyProcessIds='50060,51168',[string]$FolderName='persona-physical-followup')
$ErrorActionPreference='Stop'
$projectRoot=Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $projectRoot
if($FolderName -notin @('persona-physical-followup','persona-wind-followup')){throw 'Unreviewed followup folder'}
$relativePlan='output/ecodata-kazhydromet-closure-20261118/climate/'+$FolderName+'/request-plan.json'
$folder=Split-Path (Join-Path $projectRoot $relativePlan) -Parent
$plan=Join-Path $folder 'request-plan.json'
$adapter=Join-Path $projectRoot 'scripts/harvest_persona_fresh_draw.mjs'
$initialPlanSha=(Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash
$initialAdapterSha=(Get-FileHash -LiteralPath $adapter -Algorithm SHA256).Hash
@{status='WAITING_PRIOR_CORRECTIVE_JOBS_AND_RETRIES';dependencies=$DependencyProcessIds;plan_sha256=$initialPlanSha;adapter_sha256=$initialAdapterSha;at=[DateTime]::UtcNow.ToString('o')}|ConvertTo-Json -Compress|Add-Content -LiteralPath (Join-Path $folder 'sequencing.jsonl') -Encoding UTF8
foreach($dependency in $DependencyProcessIds.Split(',')){
  $dependencyId=[int]$dependency
  if(Get-Process -Id $dependencyId -ErrorAction SilentlyContinue){Wait-Process -Id $dependencyId -ErrorAction SilentlyContinue}
}
if((Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash -ne $initialPlanSha -or (Get-FileHash -LiteralPath $adapter -Algorithm SHA256).Hash -ne $initialAdapterSha){throw 'Pinned acquisition inputs changed during wait'}
@{status='STARTING_SEQUENTIAL_PHYSICAL_FOLLOWUP';at=[DateTime]::UtcNow.ToString('o')}|ConvertTo-Json -Compress|Add-Content -LiteralPath (Join-Path $folder 'sequencing.jsonl') -Encoding UTF8
& (Join-Path $PSScriptRoot 'resume_persona_corrective_jobs.ps1') -InitialProcessId 2147483647 -Plan $relativePlan -Adapter 'scripts/harvest_persona_fresh_draw.mjs' -MaxRetries 3
