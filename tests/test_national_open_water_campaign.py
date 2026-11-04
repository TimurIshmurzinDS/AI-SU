"""Offline campaign planning; these synthetic AOIs are not river observations."""
from copy import deepcopy
import importlib.util
import json
import os
import socket
import subprocess
import sys

import pytest

from tests.test_national_open_water_registry import build, digest, polygon, record


def campaign_module():
    assert importlib.util.find_spec('backend.eo.national_campaign') is not None, 'National campaign planner missing'
    from backend.eo import national_campaign
    return national_campaign


def tiny_registry(count=2):
    records = []
    for index in range(count):
        row = record(f'ent_river_{index}', label=f'Fixture {index}', alias=f'Alias {index}')
        geometry = polygon(50+index*.01,45,50.001+index*.01,45.001)
        row['components'][0].update(geometry=geometry,geometry_sha256=digest(geometry))
        row['resolution_suitability'] = {'status':'SUPPORTED_WITH_LIMITATIONS',
                                         'assessment_note':'Synthetic test only, not actual width evidence'}
        records.append(row)
    return build(records)


def plan(registry=None, **kwargs):
    registry = registry or tiny_registry()
    options = dict(entity_ids=[r['entity_id'] for r in registry['records']],start='2024-05-01',end='2024-05-31')
    return campaign_module().plan_campaign(registry,**(options|kwargs))


def test_plan_is_offline_and_separates_two_entities_with_shared_scope(monkeypatch, tmp_path):
    def no_network(*args,**kwargs): raise AssertionError('Planning attempted a network request')
    monkeypatch.setattr(socket,'create_connection',no_network)
    result = plan()
    assert result['processing_jobs_started'] == 0
    assert result['months'] == ['2024-05']
    assert result['resolution_m'] == 10 and result['tile_pixels'] == 600
    assert len(result['jobs']) == 2
    assert {j['provenance']['canonical_entity_id'] for j in result['jobs']} == {'ent_river_0','ent_river_1'}
    assert {j['provenance']['scope'] for j in result['jobs']} == {'KAZAKHSTAN_RIVER'}
    assert result['estimated_output_bytes'] > 40_000_000
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('options', [
    {'entity_ids':[]},{'entity_ids':['ent_river_0','ent_river_0']},{'entity_ids':['../bad']},
    {'entity_ids':['ent_absent']},{'start':'2024-06-01','end':'2024-05-31'},
    {'start':'2015-01-01','end':'2024-05-31'},{'end':'2999-01-01'},
    {'max_output_bytes':True},{'max_output_bytes':0},{'resolution_m':5},{'tile_pixels':0},
])
def test_invalid_campaign_input_fails_before_side_effects(options):
    with pytest.raises(ValueError): plan(**options)


def test_four_objects_are_rejected_by_approved_initial_profile():
    with pytest.raises(ValueError,match='OBJECT_LIMIT'): plan(tiny_registry(4))


def test_global_estimate_not_per_job_estimate_enforces_campaign_quota(tmp_path):
    # Each component alone fits 35 MB; both together do not.
    one = plan(entity_ids=['ent_river_0'],max_output_bytes=35_000_000)
    assert one['estimated_output_bytes'] < 35_000_000
    with pytest.raises(ValueError,match='BUDGET'): plan(max_output_bytes=35_000_000)
    assert list(tmp_path.iterdir()) == []


def test_plan_hash_is_stable_for_input_order_and_changes_for_budget_or_geometry():
    first = plan()
    assert first['plan_sha256'] == plan(entity_ids=['ent_river_1','ent_river_0'])['plan_sha256']
    assert first['plan_sha256'] != plan(max_output_bytes=3_000_000_000)['plan_sha256']
    registry = tiny_registry()
    registry['records'][0]['label'] = 'Tampered declaration'
    with pytest.raises(ValueError,match='REGISTRY'): plan(registry)


def test_plan_preserves_resolution_and_completeness_blockers_instead_of_ready_claim():
    row = record('ent_unassessed')
    geometry = polygon(50,45,50.001,45.001)
    row['components'][0].update(geometry=geometry,geometry_sha256=digest(geometry))
    result = plan(build([row]))
    assert result['execution_state'] == 'BLOCKED'
    assert 'RESOLUTION_SUITABILITY_UNASSESSED' in result['execution_blockers']
    assert result['jobs'][0]['provenance']['complete_reference_geometry'] is False
    assert result['scientific_validation'] == 'COMPUTED_UNVALIDATED'


def test_save_is_immutable_idempotent_and_rejects_tamper(tmp_path):
    module = campaign_module()
    result = plan()
    path = module.save_campaign(result,tmp_path)
    assert path.parent == tmp_path
    assert list(path.rglob('*.tif')) == []
    before = {p.relative_to(path).as_posix():p.read_bytes() for p in path.rglob('*') if p.is_file()}
    assert module.save_campaign(result,tmp_path) == path
    assert before == {p.relative_to(path).as_posix():p.read_bytes() for p in path.rglob('*') if p.is_file()}
    assert json.loads((path/'campaign.json').read_text())['plan_sha256'] == result['plan_sha256']
    altered = deepcopy(result)
    altered['jobs'][0]['provenance']['canonical_entity_id'] = 'ent_foreign'
    with pytest.raises(ValueError,match='CHECKSUM'): module.save_campaign(altered,tmp_path)


class SyntheticArchive:
    def __init__(self): self.requests = []
    def discover(self,geometry,start,end,**kwargs):
        from backend.eo.test_full_extent import scene
        self.requests.append((geometry,start,end))
        item = scene('synthetic-scene')
        item.update(geometry=geometry,acquisition_datetime=start+'T06:00:00Z')
        return {'state':'COMPLETE','scenes':[item],'rejected':[],'requires_credentials':False}


def pixels(source,tile):
    import numpy as np
    dims = tile['height'],tile['width']
    dry = min(point[0] for ring in tile['geometry']['coordinates'] for point in ring) > 50.005
    return {'green':np.full(dims,.2,dtype='float32'),'nir':np.full(dims,.4 if dry else .05,dtype='float32'),
            'scl':np.full(dims,6,dtype='uint8'),'valid':np.ones(dims,dtype=bool)}


def test_real_raster_run_resumes_global_tile_budget_and_keeps_entity_areas_separate(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(),tmp_path)
    archive = SyntheticArchive()
    first = module.run_campaign(path,max_tiles=1,archive=archive,reader=pixels)
    assert first['completed_tile_tasks'] == 1
    assert first['state'] == 'PAUSED_BUDGET'
    assert len(list(path.rglob('*.target.tif'))) == 1
    final = module.run_campaign(path,max_tiles=1,archive=archive,reader=pixels)
    assert final['completed_tile_tasks'] == 2 and final['state'] == 'COMPLETE'
    assert len(archive.requests) == 2
    from backend.eo.archive_jobs import load_published_result
    results = {load_published_result(p,verify_masks=True)['provenance']['canonical_entity_id']:
               load_published_result(p,verify_masks=True)['monthly'][0]['water_area_km2']
               for p in (path/'jobs').iterdir() if p.is_dir() and p.name.startswith('open-s2-')}
    assert results['ent_river_0'] > 0 and results['ent_river_1'] == 0
    assert module.campaign_status(path)['occupied_output_bytes'] < 4_000_000_000
    assert module.run_campaign(path,max_tiles=1,archive=archive,reader=pixels)['state'] == 'COMPLETE'
    assert len(archive.requests) == 2


def test_cancel_requires_explicit_resume_and_unassessed_object_never_downloads(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(),tmp_path)
    archive = SyntheticArchive()
    assert module.cancel_campaign(path)['state'] == 'CANCELLED'
    assert module.run_campaign(path,archive=archive,reader=pixels)['state'] == 'CANCELLED'
    assert archive.requests == []
    assert module.run_campaign(path,max_tiles=1,archive=archive,reader=pixels,resume_cancelled=True)['completed_tile_tasks'] == 1
    row = record('ent_unknown')
    row['components'][0].update(geometry=polygon(50,45,50.001,45.001),geometry_sha256=digest(polygon(50,45,50.001,45.001)))
    blocked = module.save_campaign(plan(build([row])),tmp_path)
    assert module.run_campaign(blocked,archive=archive,reader=pixels)['state'] == 'BLOCKED'
    assert len(archive.requests) == 1


def test_occupied_campaign_bytes_and_metadata_writes_share_the_quota(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(max_output_bytes=50_000_000),tmp_path)
    # The file may represent a previous cache or interrupted output; it is not ignored.
    with (path/'operator-cache.bin').open('wb') as stream: stream.truncate(49_500_000)
    archive = SyntheticArchive()
    state = module.run_campaign(path,archive=archive,reader=pixels)
    assert state['state'] == 'PAUSED_DISK_BUDGET'
    assert archive.requests == []
    assert state['occupied_output_bytes'] <= 50_000_000


def test_running_campaign_has_one_os_owned_worker_and_validation_precedes_cancellation(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(),tmp_path)
    from backend.eo.archive_jobs import job_lock
    with job_lock(path):
        with pytest.raises(ValueError,match='ALREADY_RUNNING'): module.run_campaign(path)
    module.cancel_campaign(path)
    with pytest.raises(ValueError): module.run_campaign(path,workers=2,resume_cancelled=True)
    assert module.campaign_status(path)['state'] == 'CANCELLED'


def test_archive_write_guard_counts_existing_files_and_atomic_staging_before_write(tmp_path):
    from backend.eo import archive_jobs
    assert hasattr(archive_jobs,'output_budget'), 'Archive output writer lacks campaign-wide guard'
    archive_jobs._atomic_json(tmp_path/'existing.json',{'value':'x'*1000})
    original = (tmp_path/'existing.json').read_bytes()
    with archive_jobs.output_budget(tmp_path,max_bytes=1500):
        with pytest.raises(ValueError,match='OUTPUT_BUDGET'):
            archive_jobs._atomic_json(tmp_path/'existing.json',{'value':'y'*1000})
        with pytest.raises(ValueError,match='OUTPUT_BUDGET'):
            archive_jobs._atomic_json(tmp_path/'second.json',{'value':'z'*1000})
    assert (tmp_path/'existing.json').read_bytes() == original
    assert not (tmp_path/'second.json').exists()
    assert list(tmp_path.glob('.pending-*')) == []


def test_huge_catalogue_is_blocked_by_real_writer_without_leaking_partial_files(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(max_output_bytes=50_000_000),tmp_path)
    class OversizedArchive(SyntheticArchive):
        def discover(self,*args,**kwargs):
            result = super().discover(*args,**kwargs)
            result['unexpected_vendor_metadata'] = 'x'*51_000_000
            return result
    state = module.run_campaign(path,archive=OversizedArchive(),reader=pixels)
    assert state['state'] == 'PAUSED_DISK_BUDGET'
    assert not list(path.rglob('catalogue.json'))
    assert state['occupied_output_bytes'] < 50_000_000


def test_guarded_archive_run_rejects_thread_workers_before_any_requests(tmp_path):
    from backend.eo import archive_jobs
    from backend.eo.test_archive_jobs import create
    folder = create(tmp_path)
    archive = SyntheticArchive()
    with archive_jobs.output_budget(tmp_path,max_bytes=100_000_000):
        with pytest.raises(ValueError,match='SERIAL'): archive_jobs.run_job(folder,archive=archive,reader=pixels,workers=2)
    assert archive.requests == []


def test_campaign_rejects_independently_rehashed_job_parameter_change(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(),tmp_path)
    module.run_campaign(path,max_tiles=1,archive=SyntheticArchive(),reader=pixels)
    from backend.eo import archive_jobs
    folder = next((path/'jobs').glob('open-s2-*'))
    job = archive_jobs._load(folder/'plan.json')
    job['threshold'] = .99
    archive_jobs._atomic_json(folder/'plan.json',job)
    with pytest.raises(ValueError,match='BINDING'): module.campaign_status(path)


def test_cli_plan_and_status_run_without_network_or_raster_files(tmp_path):
    registry = tmp_path/'registry.json'
    registry.write_text(json.dumps(tiny_registry()),encoding='utf-8')
    command = [sys.executable,'-c',
        "import socket,runpy; socket.socket.connect=lambda *a,**k: (_ for _ in ()).throw(AssertionError('network forbidden')); runpy.run_module('backend.eo.national_cli',run_name='__main__')"]
    result = subprocess.run(command+['plan','--registry',str(registry),'--entity-id','ent_river_0',
        '--start','2024-05-01','--end','2024-05-31','--root',str(tmp_path/'campaigns')],
        capture_output=True,text=True,timeout=30)
    assert result.returncode == 0,result.stderr
    response = json.loads(result.stdout)
    assert response['state'] == 'PLANNED' and response['processing_jobs_started'] == 0
    status = subprocess.run(command+['status',response['campaign']],capture_output=True,text=True,timeout=30)
    assert status.returncode == 0,status.stderr
    assert json.loads(status.stdout)['completed_tile_tasks'] == 0
    assert not list(tmp_path.rglob('*.tif'))


def test_publish_verifies_real_products_and_never_starts_missing_jobs(tmp_path):
    module = campaign_module()
    path = module.save_campaign(plan(),tmp_path)
    with pytest.raises(ValueError,match='INCOMPLETE'): module.publish_campaign(path)
    module.run_campaign(path,max_tiles=2,archive=SyntheticArchive(),reader=pixels)
    assert module.publish_campaign(path)['state'] == 'COMPLETE'
    mask = next(path.rglob('*.target.tif'))
    mask.write_bytes(b'corrupt')
    with pytest.raises(ValueError): module.publish_campaign(path)


def test_catalogue_json_is_portable_for_kazakh_labels_on_ascii_console(tmp_path):
    records = tiny_registry()['records']
    records[0]['label'] = 'Жайық'
    registry = tmp_path/'kazakh-registry.json'
    registry.write_text(json.dumps(build(records)),encoding='utf-8')
    result = subprocess.run([sys.executable,'-m','backend.eo.national_cli','catalog','--registry',str(registry)],
        env=os.environ|{'PYTHONIOENCODING':'ascii'},capture_output=True,text=True,timeout=30)
    assert result.returncode == 0,result.stderr
    assert json.loads(result.stdout)['records'][0]['label'] == 'Жайық'


def test_raster_pending_writes_reserve_space_before_touching_previous_masks(tmp_path):
    import numpy as np
    from backend.eo import archive_jobs
    tile = plan()['jobs'][0]['grid']['tiles'][0]
    original = tmp_path/(tile['tile_id']+'.target.tif')
    original.write_bytes(b'previous-immutable-mask')
    dims = tile['height'],tile['width']
    with archive_jobs.output_budget(tmp_path,max_bytes=1000):
        with pytest.raises(ValueError,match='OUTPUT_BUDGET'):
            archive_jobs._save_target_mask(tmp_path,tmp_path,tile,np.ones(dims,bool),np.ones(dims,'uint8'))
        with pytest.raises(ValueError,match='OUTPUT_BUDGET'):
            archive_jobs._save_tile(tmp_path,tile,{})
    assert original.read_bytes() == b'previous-immutable-mask'
    assert len(list(tmp_path.iterdir())) == 1
