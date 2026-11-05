import pytest
from shapely.geometry import box, mapping, shape
from scripts.build_basin_satellite_plan import make_job, verified_crosswalk


def test_stable_crosswalk_requires_exact_identity_and_boundary():
    row={'subject_id':'entity','predicate':'SOURCE_ID_HAS_REFERENCE_GEOMETRY','object_id':'HydroLAKES:135',
         'edge_sha256':'a'*64,'evidence_json':{'match_method':'STABLE_HYDROLAKES_ID','source_feature_id':'135',
             'boundary_sha256':'b'*64,'source_sha256':'c'*64}}
    assert verified_crosswalk(row,'entity',135,'b'*64)
    assert not verified_crosswalk(row,'entity',171603,'b'*64)
    assert not verified_crosswalk(row,'entity',135,'d'*64)


def test_plan_preserves_source_and_bounds_search_area():
    feature={'properties':{'Hylak_id':135,'Country':'Kazakhstan'},'geometry':mapping(box(77,43.8,77.1,43.9))}
    job=make_job(feature,'2026-09','sourcehash','entity')
    assert job['canonical_entity_id']=='entity'
    assert job['source_feature_id']=='135'
    assert job['source_geometry']==feature['geometry']
    assert shape(job['aoi_geometry']).covers(shape(feature['geometry']))
    assert job['period_end']=='2026-09-30'
    assert job['state']=='PLANNED_NOT_OBSERVED'
    assert job['target_association']=='REFERENCE_WATERBODY_SEARCH_ENVELOPE'


def test_china_reference_is_not_fabricated_plant_identity():
    f={'properties':{'Hylak_id':171603,'Country':'China'},'geometry':mapping(box(80.5,43.9,80.6,44.0))}
    j=make_job(f,'2026-09','hash',None)
    assert j['canonical_entity_id'] is None
    assert 'CANONICAL_ENTITY_CROSSWALK_REQUIRED_BEFORE_DWH_INGEST' in j['flags']


def test_unbounded_aoi_fails():
    f={'properties':{'Hylak_id':12},'geometry':mapping(box(70,40,80,50))}
    with pytest.raises(ValueError,match='area'):make_job(f,'2026-09','hash',None)
