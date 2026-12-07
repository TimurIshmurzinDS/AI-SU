import hashlib
import json
from pathlib import Path
import pytest
from src.orchestration import basin_profile as basin


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def project(tmp_path):
    (tmp_path/'scripts').mkdir()
    (tmp_path/'AI-For-Energy-parser').mkdir()
    script=tmp_path/'scripts/fixture.py'
    script.write_text('import pathlib,sys\np=pathlib.Path(sys.argv[1]);p.write_text(p.read_text()+"x" if p.exists() else "x")\n',encoding='utf8')
    return tmp_path


def stage(name, output, **extra):
    return {'id':name,'command':['{python}','scripts/fixture.py',output],
            'cwd':'project','inputs':[],'outputs':[{'path':output}],**extra}


def catalog(root,sources):
    sources=[{**s,'stages':{v['id']:{'availability':'command',**v}for v in s['stages']}}for s in sources]
    p=root/'catalog.json';p.write_text(json.dumps({'schema_version':1,'profile_id':'ili-balkhash-water-energy','pipelines':sources}))
    return p


def run(root,sources,**kwargs):
    return basin.run_profile(catalog(root,sources),project_root=root,**kwargs)


def test_default_plan_never_executes(tmp_path):
    root=project(tmp_path)
    result=run(root,[{'id':'one','stages':[stage('audit','audit.txt')]}])
    assert result['status']=='PLANNED'
    assert not (root/'audit.txt').exists()


def test_resume_skips_proved_work_but_always_runs_audit_verify(tmp_path):
    root=project(tmp_path)
    sources=[{'id':'one','stages':[stage(n,n+'.txt') for n in ('acquire','audit','normalize','ingest','verify')]}]
    first=run(root,sources,apply=True)
    assert first['status']=='SUCCEEDED'
    second=run(root,sources,apply=True)
    statuses={r['stage_id']:r['status']for r in second['stages']}
    assert statuses=={'acquire':'VERIFIED_CACHED','audit':'SUCCEEDED','normalize':'VERIFIED_CACHED','ingest':'VERIFIED_CACHED','verify':'SUCCEEDED'}
    assert (root/'audit.txt').read_text()=='x'  # historical receipts restored
    assert (root/'verify.txt').read_text()=='x'
    audit=next(s for s in second['stages']if s['stage_id']=='audit')
    assert Path(audit['preserved_historical_outputs'][0]['after_path']).read_text()=='xx'
    assert all(digest(root/p['path'])==p['sha256'] for p in audit['output_proofs'])
    assert (root/'ingest.txt').read_text()=='x'


def test_changed_input_invalidates_cached_normalize(tmp_path):
    root=project(tmp_path);(root/'input.txt').write_text('a')
    sources=[{'id':'one','stages':[stage('normalize','out.txt',inputs=[{'path':'input.txt'}])]}]
    run(root,sources,apply=True);(root/'input.txt').write_text('b')
    result=run(root,sources,apply=True)
    assert result['stages'][0]['status']=='SUCCEEDED'
    assert (root/'out.txt').read_text()=='xx'


def test_bad_pinned_snapshot_is_not_overwritten(tmp_path):
    root=project(tmp_path);(root/'raw.txt').write_text('changed')
    result=run(root,[{'id':'one','stages':[stage('acquire','raw.txt',outputs=[{'path':'raw.txt','sha256':'a'*64}],immutable=True)]}],apply=True)
    assert result['stages'][0]['status']=='FAILED'
    assert (root/'raw.txt').read_text()=='changed'


def test_fail_dependents_continue_independent_and_manual_not_success(tmp_path):
    root=project(tmp_path)
    (root/'scripts/fail.py').write_text('raise SystemExit(3)')
    sources=[{'id':'bad','stages':[stage('audit','bad.txt',command=['{python}','scripts/fail.py']),stage('ingest','never.txt')]},
             {'id':'good','stages':[stage('audit','good.txt')]},
             {'id':'manual','blocked':{'kind':'manual','reason':'Provider archive required'},'stages':[stage('acquire','manual.txt')]}]
    result=run(root,sources,apply=True)
    assert [s['status']for s in result['stages']]==['FAILED','BLOCKED_DEPENDENCY','SUCCEEDED','BLOCKED_MANUAL']
    assert not (root/'never.txt').exists() and (root/'good.txt').exists()


@pytest.mark.parametrize('command', [['{python}','../outside.py'],['powershell','-Command','echo unsafe'],['{python}','-c','print(1)'],['{python}','scripts/fixture.py','--password','secret'],['{python}','scripts/fixture.py','--url','postgresql://user:password@host/db']])
def test_rejects_unsafe_commands(tmp_path,command):
    root=project(tmp_path)
    with pytest.raises(ValueError):run(root,[{'id':'one','stages':[stage('audit','x',command=command)]}])


def test_only_selected_source_runs_and_logs_redact_secrets(tmp_path,monkeypatch):
    root=project(tmp_path);monkeypatch.setenv('PROVIDER_API_TOKEN','secret-test-value')
    (root/'scripts/print.py').write_text('import os\nprint(os.environ["PROVIDER_API_TOKEN"])\n')
    sources=[{'id':'one','stages':[stage('audit','unused',command=['{python}','scripts/print.py'],outputs=[])]},
             {'id':'two','stages':[stage('audit','two.txt')]}]
    result=run(root,sources,apply=True,source_ids=['one'])
    assert len(result['stages'])==1 and not (root/'two.txt').exists()
    for path in (root/'AI-For-Energy-parser/storage/orchestration').rglob('*'):
        if path.is_file():assert 'secret-test-value' not in path.read_text(errors='ignore')


def test_fixed_snapshot_adoption_is_distinct_and_changed_command_blocks(tmp_path):
    root=project(tmp_path);(root/'raw.txt').write_text('historical')
    sources=[{'id':'one','refresh_capability':'fixed_snapshot','stages':[stage('normalize','raw.txt',outputs=[{'path':'raw.txt','sha256':digest(root/'raw.txt')}])]}]
    first=run(root,sources,apply=True)
    assert first['stages'][0]['status']=='REUSED_VERIFIED_SNAPSHOT'
    assert run(root,sources,apply=True)['stages'][0]['status']=='VERIFIED_CACHED'
    (root/'scripts/fixture.py').write_text('raise SystemExit(99)')
    assert run(root,sources,apply=True)['stages'][0]['status']=='BLOCKED_STALE_SNAPSHOT'
    assert (root/'raw.txt').read_text()=='historical'


def test_fixed_snapshot_missing_never_runs_acquisition(tmp_path):
    root=project(tmp_path)
    result=run(root,[{'id':'one','refresh_capability':'fixed_snapshot','stages':[stage('acquire','missing.txt')]}],apply=True)
    assert result['stages'][0]['status']=='BLOCKED_STALE_SNAPSHOT'
    assert not (root/'missing.txt').exists()


def test_failed_audit_restores_old_receipt_and_captures_new(tmp_path):
    root=project(tmp_path);(root/'receipt.json').write_text('historical')
    (root/'scripts/fail.py').write_text('from pathlib import Path\nPath("receipt.json").write_text("new failed audit")\nraise SystemExit(1)')
    result=run(root,[{'id':'one','stages':[stage('audit','receipt.json',command=['{python}','scripts/fail.py'])]}],apply=True)
    assert result['stages'][0]['status']=='FAILED'
    assert (root/'receipt.json').read_text()=='historical'
    assert Path(result['stages'][0]['preserved_historical_outputs'][0]['after_path']).read_text()=='new failed audit'


def test_changed_fixed_input_is_blocked_without_overwrite(tmp_path):
    root=project(tmp_path);(root/'input.txt').write_text('corrupt')
    result=run(root,[{'id':'one','refresh_capability':'fixed_snapshot','stages':[stage('normalize','out.txt',inputs=[{'path':'input.txt','sha256':'a'*64}])]}],apply=True)
    assert result['stages'][0]['status']=='BLOCKED_STALE_SNAPSHOT'
    assert not (root/'out.txt').exists()


def test_existing_full_run_lock_prevents_basin_apply(tmp_path):
    root=project(tmp_path)
    from src.orchestration.full_run import RunLock,PipelineAlreadyRunningError
    with RunLock(root/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        with pytest.raises(PipelineAlreadyRunningError):
            run(root,[{'id':'one','stages':[stage('audit','out.txt')]}],apply=True)


def test_cli_defaults_to_plan(tmp_path):
    import typer
    from typer.testing import CliRunner
    from src.cli_basin import register_basin_commands
    root=project(tmp_path);p=catalog(root,[{'id':'one','stages':[stage('audit','out.txt')]}])
    app=typer.Typer();register_basin_commands(app)
    # Path confinement must reject catalogs outside the actual project; no command runs.
    result=CliRunner().invoke(app,['--catalog',str(p)])
    assert result.exit_code==2
    assert not (root/'out.txt').exists()


def test_database_dsn_secrets_are_redacted_without_environment_values():
    value=basin.redact('postgresql+psycopg://hydro:unknown-pass@localhost:5433/db redis://alice:redis-pass@host')
    assert 'unknown-pass' not in value and 'redis-pass' not in value


def test_cached_ingest_with_manual_verification_is_partial(tmp_path):
    root=project(tmp_path);(root/'ingestion.json').write_text('historical load receipt')
    sources=[{'id':'one','stages':[stage('ingest','ingestion.json',outputs=[{'path':'ingestion.json','sha256':digest(root/'ingestion.json')}]),
        stage('verify','unused',availability='manual',command=None,outputs=[])]}]
    result=run(root,sources,apply=True)
    assert result['status']=='PARTIAL'
    assert result['stages'][0]['status']=='REUSED_VERIFIED_SNAPSHOT'
    assert result['stages'][1]['status']=='BLOCKED_MANUAL'


def test_child_dotenv_bare_token_is_redacted_without_exporting(tmp_path,monkeypatch):
    root=project(tmp_path);monkeypatch.delenv('PRIVATE_API_TOKEN',raising=False)
    (root/'.env').write_text('PRIVATE_API_TOKEN=child-only-bare-secret\n')
    (root/'scripts/print.py').write_text('from dotenv import dotenv_values\nprint(dotenv_values(".env")["PRIVATE_API_TOKEN"])')
    result=run(root,[{'id':'one','stages':[stage('audit','unused',command=['{python}','scripts/print.py'],outputs=[])]}],apply=True)
    assert result['status']=='SUCCEEDED'
    assert 'child-only-bare-secret' not in Path(result['stages'][0]['log_path']).read_text()
    import os
    assert 'PRIVATE_API_TOKEN' not in os.environ
