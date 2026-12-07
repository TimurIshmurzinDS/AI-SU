"""CLI registration for the existing parser's basin execution profile."""
from pathlib import Path
import json
import typer


def register_basin_commands(app):
    from src.orchestration.hydro_refresh_dwh import register_command
    register_command(app)
    from src.orchestration.gdo_refresh import register_command as register_gdo
    register_gdo(app)
    from src.orchestration.gfm_refresh import register_command as register_gfm
    register_gfm(app)
    from src.orchestration.water_index_refresh import register_command as register_water_indices
    register_water_indices(app)
    @app.command('basin-modis-refresh')
    def modis_refresh(dataset: str = typer.Option(..., '--dataset'), year: int = typer.Option(..., '--year'),
                      output: Path = typer.Option(..., '--output'), apply: bool = typer.Option(False, '--apply'),
                      allow_download: bool = typer.Option(False, '--allow-download'), load_dwh: bool = typer.Option(False, '--load-dwh'),
                      scope_manifest: Path = typer.Option(None, '--scope-manifest')):
        from src.orchestration.modis_refresh import run
        from src.orchestration.basin_profile import redact
        try:result=run(dataset,year,output,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}))
            raise typer.Exit(1) from exc
        typer.echo(json.dumps(result,default=str))
    @app.command('basin-esri-refresh')
    def esri_refresh(year: int = typer.Option(..., '--year'), apply: bool = typer.Option(False, '--apply'),
                     allow_download: bool = typer.Option(False, '--allow-download'), load_dwh: bool = typer.Option(False, '--load-dwh'),
                     scope_manifest: Path = typer.Option(None, '--scope-manifest')):
        from src.orchestration.esri_refresh import run
        from src.orchestration.basin_profile import redact
        try:result=run(year,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}))
            raise typer.Exit(1) from exc
        typer.echo(json.dumps(result))
    @app.command('basin-jrc-refresh')
    def jrc_refresh(months: str = typer.Option(..., '--months'), apply: bool = typer.Option(False, '--apply'),
                    allow_download: bool = typer.Option(False, '--allow-download'), load_dwh: bool = typer.Option(False, '--load-dwh'),
                    scope_manifest: Path = typer.Option(None, '--scope-manifest')):
        from src.orchestration.jrc_refresh import run
        from src.orchestration.basin_profile import redact
        try:result=run([m.strip() for m in months.split(',')],apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}))
            raise typer.Exit(1) from exc
        typer.echo(json.dumps(result))
    @app.command('basin-climate-refresh')
    def climate_refresh(start: str = typer.Option(..., '--start'), end: str = typer.Option(..., '--end'),
                        output: Path = typer.Option(..., '--output'), station_code: list[str] = typer.Option([], '--station-code'),
                        apply: bool = typer.Option(False, '--apply'), allow_download: bool = typer.Option(False, '--allow-download'),
                        load_dwh: bool = typer.Option(False, '--load-dwh'), scope_manifest: Path = typer.Option(None, '--scope-manifest')):
        from src.orchestration.basin_profile import PROJECT, redact
        from src.orchestration.kazhydromet_climate_refresh import run
        try:
            result=run(PROJECT,start,end,station_code,output,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}))
            raise typer.Exit(1) from exc
        typer.echo(json.dumps(result,default=str))
    @app.command('basin-hydro-refresh')
    def hydro_refresh(start: str = typer.Option(..., '--start'), end: str = typer.Option(..., '--end'),
                      output: Path = typer.Option(..., '--output'), station_code: list[str] = typer.Option([], '--station-code'),
                      apply: bool = typer.Option(False, '--apply'), allow_download: bool = typer.Option(False, '--allow-download'),
                      scope_manifest: Path = typer.Option(None, '--scope-manifest')):
        if allow_download and not apply:
            raise typer.BadParameter('--allow-download requires --apply')
        from src.orchestration.kazhydromet_hydro_refresh import run
        try:
            result = run(start, end, output, station_code, allow_download, apply, scope_manifest=scope_manifest)
        except Exception as exc:
            from src.orchestration.basin_profile import redact
            typer.echo(json.dumps({'status': 'FAILED', 'error': redact(str(exc))}))
            raise typer.Exit(1) from exc
        typer.echo(json.dumps({k: result[k] for k in ('status', 'requested_period', 'observations', 'numeric_observations', 'network_used', 'output', 'receipt_path') if k in result}))
    @app.command('basin-refresh')
    def basin_refresh(
        months: str = typer.Option(..., '--months', help='Comma-separated distinct completed YYYY-MM months.'),
        scope: str = typer.Option('ili-balkhash-connected-v1', '--scope'),
        scope_manifest: Path | None = typer.Option(None, '--scope-manifest', help='Checksum-verified analytical scope manifest.'),
        apply: bool = typer.Option(False, '--apply'),
        allow_download: bool = typer.Option(False, '--allow-download'),
        load_dwh: bool = typer.Option(False, '--load-dwh', help='Load verified versioned CHIRPS data into DWH; requires --apply.'),
    ):
        from src.orchestration.basin_refresh import refresh_chirps
        from src.orchestration.basin_profile import redact
        from src.orchestration.full_run import PipelineAlreadyRunningError
        try:
            result=refresh_chirps([m.strip() for m in months.split(',')],apply=apply,allow_download=allow_download,scope_id=scope,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except (ValueError,OSError,PipelineAlreadyRunningError) as exc:
            typer.echo(json.dumps({'status':'REJECTED','reason':redact(str(exc))}))
            raise typer.Exit(2) from exc
        typer.echo(json.dumps({k:result[k]for k in ('status','run_id','report_path','refresh_output_directory','destination')}))
        if result['status']=='PARTIAL':raise typer.Exit(1)

    @app.command('basin-run')
    def basin_run(
        catalog: Path | None = typer.Option(None, '--catalog', help='Reviewed project-local execution catalog.'),
        source: list[str] = typer.Option([], '--source', help='Repeat a pipeline ID or provider source ID to select.'),
        apply: bool = typer.Option(False, '--apply', help='Execute stages; otherwise only produce a plan.'),
        dry_run: bool = typer.Option(False, '--dry-run', '--plan', help='Explicitly request a nonexecuting plan.'),
        timeout_seconds: int = typer.Option(3600, '--timeout-seconds', min=1, max=86400),
    ):
        from src.orchestration.basin_profile import PROJECT, run_profile
        from src.orchestration.full_run import PipelineAlreadyRunningError
        if apply and dry_run:
            raise typer.BadParameter('--apply and --dry-run are mutually exclusive')
        path = catalog or PROJECT / 'data/assessment_context/water_energy_pipeline_catalog.json'
        try:
            result = run_profile(path, apply=apply, source_ids=source, timeout_seconds=timeout_seconds)
        except (ValueError, OSError, PipelineAlreadyRunningError) as exc:
            from src.orchestration.basin_profile import redact
            typer.echo(json.dumps({'status':'REJECTED', 'reason':redact(str(exc))}))
            raise typer.Exit(2) from exc
        typer.echo(json.dumps({'status':result['status'], 'run_id':result['run_id'],
                              'source_ids':result['source_ids'], 'report_path':result['report_path'],
                              'stages':[{'source_id':r['source_id'],'stage_id':r['stage_id'],'status':r['status']}for r in result['stages']]}))
        if result['status']=='PARTIAL':
            raise typer.Exit(1)
