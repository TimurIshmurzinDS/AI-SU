from copy import deepcopy
import pytest
from shapely.geometry import box,mapping
from scripts.ingest_scoped_osm_references import source_row

def fixture():
    return {'id':'way/12','geometry':mapping(box(1,1,2,2)),'properties':{'osm_ref':'way/12','source_url':'https://www.openstreetmap.org/way/12','osm_version':3,'osm_timestamp':'2024-01-01T00:00:00Z','tags':{'waterway':'dam'}}}

def test_source_reference_keeps_version_and_never_asserts_flow():
    r=source_row(fixture(),{'type':'way','id':12,'version':3,'timestamp':'2024-01-01T00:00:00Z','tags':{'waterway':'dam'}},box(0,0,3,3),'boundary','raw',{})
    assert r['reference_feature_id']=='OSM:way/12'
    assert r['feature_type']=='osm_water_energy_context'
    assert r['properties']['confirmed_hydrological_connection'] is False

@pytest.mark.parametrize('change',[{'tags':{'waterway':'river'}},{'version':2}])
def test_mismatch_raw_source_rejected(change):
    raw={'type':'way','id':12,'version':3,'timestamp':'2024-01-01T00:00:00Z','tags':{'waterway':'dam'}};raw.update(change)
    with pytest.raises(ValueError):source_row(fixture(),raw,box(0,0,3,3),'boundary','raw',{})
