import copy
import pytest
from scripts.run_basin_satellite_plan import prepare_jobs
from scripts.build_basin_satellite_plan import make_job


def request():
    return make_job({'geometry':{'type':'Polygon','coordinates':[[[77,44],[77.01,44],[77.01,44.01],[77,44.01],[77,44]]]},
        'properties':{'Hylak_id':135,'Country':'Kazakhstan'}},'2026-09','a'*64,None)


def test_seed_and_reference_identity_survive_execution_plan(tmp_path):
    row=request()
    jobs=prepare_jobs({'jobs':[row]},tmp_path)
    import json
    plan=json.loads((jobs[0]/'plan.json').read_text())
    assert plan['target_association']=='CONNECTED_TO_REFERENCE_SEED'
    assert plan['reference_seed']['geometry']==row['source_geometry']
    assert plan['provenance']['reference_object_id']=='hydrolakes:135'
    assert plan['provenance']['canonical_entity_id'] is None


@pytest.mark.parametrize('field,value',[('aoi_geometry_sha256','0'*64),('source_geometry_sha256','0'*64),
    ('aoi_area_km2',3000),('aoi_area_km2',2000),('period_end','2026-10-01')])
def test_unverified_or_unbounded_request_is_refused(tmp_path,field,value):
    row=request();row[field]=value
    with pytest.raises(ValueError):prepare_jobs({'jobs':[row]},tmp_path)


def test_duplicate_request_ids_are_refused_before_creating_job(tmp_path):
    row=request()
    with pytest.raises(ValueError):prepare_jobs({'jobs':[row,copy.deepcopy(row)]},tmp_path)
    assert not list(tmp_path.iterdir())
