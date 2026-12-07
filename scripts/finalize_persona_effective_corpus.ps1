param([int]$DependencyProcessId=50416,[string]$ProviderErrorsPath='output/ecodata-kazhydromet-closure-20261118/climate/provider-errors-final-v1.json')
$ErrorActionPreference='Stop'
$projectRoot=Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $projectRoot
$folder=Join-Path $projectRoot ('output/ecodata-kazhydromet-closure-20261118/climate/persona-effective-finalization/attempts/'+[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffff'))
New-Item -ItemType Directory -Path $folder -Force|Out-Null
$files=@('scripts/normalize_persona_effective_corpus.py','scripts/normalize_persona_closure.py','scripts/verify_persona_effective_corpus.py','scripts/reconcile_persona_provider_errors.py','output/ecodata-kazhydromet-closure-20261118/climate/unit-proofs/persona-temperature.json','output/ecodata-kazhydromet-closure-20261118/climate/unit-proofs/persona-precipitation.json')
$pins=@{}
foreach($file in $files){$pins[$file]=(Get-FileHash -LiteralPath (Join-Path $projectRoot $file) -Algorithm SHA256).Hash}
@{status='WAITING_ALL_CORRECTIVE_AND_PHYSICAL_JOBS';dependency=$DependencyProcessId;provider_errors_path=$ProviderErrorsPath;adapter_proofs=$pins;at=[DateTime]::UtcNow.ToString('o')}|ConvertTo-Json -Depth 6|Set-Content -LiteralPath (Join-Path $folder 'queued.json') -Encoding UTF8
if($DependencyProcessId -gt 0 -and (Get-Process -Id $DependencyProcessId -ErrorAction SilentlyContinue)){Wait-Process -Id $DependencyProcessId -ErrorAction SilentlyContinue}
foreach($file in $files){if((Get-FileHash -LiteralPath (Join-Path $projectRoot $file) -Algorithm SHA256).Hash -ne $pins[$file]){throw 'Final normalization adapter changed: explicit review/resume required'}}
$python=Join-Path $projectRoot '.venv/Scripts/python.exe'
$output='output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/persona-effective-v1'
& $python scripts/reconcile_persona_provider_errors.py --output $ProviderErrorsPath *> (Join-Path $folder 'provider-errors.log')
if($LASTEXITCODE -ne 0){throw 'Provider error evidence reconciliation failed'}
& $python scripts/normalize_persona_effective_corpus.py --output $output --provider-errors $ProviderErrorsPath *> (Join-Path $folder 'normalize.log')
if($LASTEXITCODE -ne 0){throw 'Normalization failed or acquisition incomplete; see normalize.log'}
& $python scripts/normalize_persona_effective_corpus.py --output $output --replay-from $output *> (Join-Path $folder 'replay.log')
if($LASTEXITCODE -ne 0){throw 'Immutable replay failed; see replay.log'}
& $python scripts/verify_persona_effective_corpus.py --folder $output *> (Join-Path $folder 'readback.log')
if($LASTEXITCODE -ne 0){throw 'Exact source readback failed; see readback.log'}
@{status='NORMALIZED_REPLAY_AND_SOURCE_READBACK_VERIFIED_NOT_DWH_LOADED';at=[DateTime]::UtcNow.ToString('o');output=$output;provider_errors_path=$ProviderErrorsPath}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $folder 'completed.json') -Encoding UTF8
