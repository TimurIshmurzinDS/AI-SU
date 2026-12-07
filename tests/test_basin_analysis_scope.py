import hashlib
import json

import pytest
from shapely.geometry import box, mapping

from scripts.basin_analysis_scope import load_analysis_scope


def publication(tmp_path):
    def write(name, features):
        path=tmp_path/name
        path.write_text(json.dumps({'type':'FeatureCollection','features':features}),encoding='utf8')
        return {'path':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    def feature(geometry, identifier):
        return {'type':'Feature','properties':{'HYBAS_ID':identifier},'geometry':mapping(geometry)}
    boundary=write('boundary.json',[feature(box(75,45,77,46),0)])
    zones=write('zones.json',[feature(box(75,45,76,46),1),feature(box(76,45,77,46),2)])
    path=tmp_path/'scope.json'
    path.write_text(json.dumps({'scope_id':'balkhash-alakol-kz-v1','boundary':boundary,'zones':{**zones,'count':2}}))
    return path


def test_scope_uses_checked_dynamic_partition_and_new_grid(tmp_path):
    result=load_analysis_scope(publication(tmp_path),root=tmp_path,resolution=500)
    assert result['zone_count']==2
    assert result['aggregate_id']=='balkhash-alakol-kz-v1-basin'
    assert result['profile']['transform'].a==500
    assert result['profile']['crs']=='EPSG:6933'
    assert result['profile']['width']>0


def test_rejects_stale_geometry_before_processing(tmp_path):
    path=publication(tmp_path)
    (tmp_path/'zones.json').write_text('{}')
    with pytest.raises(ValueError,match='checksum'):load_analysis_scope(path,root=tmp_path)


def test_rejects_declared_count_mismatch(tmp_path):
    path=publication(tmp_path)
    manifest=json.loads(path.read_text());manifest['zones']['count']=193
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='count'):load_analysis_scope(path,root=tmp_path)


def test_rejects_geometric_gap_even_with_matching_checksums(tmp_path):
    path=publication(tmp_path)
    zones=tmp_path/'zones.json';data=json.loads(zones.read_text())
    data['features'][1]['geometry']=mapping(box(76.1,45,77,46));zones.write_text(json.dumps(data))
    manifest=json.loads(path.read_text());manifest['zones']['sha256']=hashlib.sha256(zones.read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='partition'):load_analysis_scope(path,root=tmp_path)


def test_explicit_scope_requires_zone_fingerprint(tmp_path):
    path=publication(tmp_path);data=json.loads(path.read_text());del data['zones']['sha256'];path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='fingerprint'):load_analysis_scope(path,root=tmp_path)


def test_explicit_management_residual_keeps_distinct_source_identity(tmp_path):
    path=publication(tmp_path);zones=tmp_path/'zones.json';data=json.loads(zones.read_text())
    data['features'][0]['properties']['zone_id']='1'
    data['features'][1]['properties']={'zone_id':'scope:management-residual','source_class':'management_residual'}
    zones.write_text(json.dumps(data));manifest=json.loads(path.read_text())
    manifest['zones'].update(zone_id_field='zone_id',sha256=hashlib.sha256(zones.read_bytes()).hexdigest())
    path.write_text(json.dumps(manifest));result=load_analysis_scope(path,root=tmp_path)
    assert result['zone_ids']==['1','scope:management-residual']
    assert 'HYBAS_ID' not in result['zones'][1]['properties']
