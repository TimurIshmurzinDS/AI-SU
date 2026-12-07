import json
import pytest
from shapely.geometry import box, mapping, shape
from scripts.build_balkhash_alakol_scope import clip_features, partition_audit, immutable_write, scope_boundary, analytical_partition


def feature(key,geometry):
    return {'type':'Feature','properties':{'HYBAS_ID':key},'geometry':mapping(geometry)}


def test_scope_is_country_intersection_not_connected_drainage():
    basin=box(0,0,4,2);country=box(0,0,3,2)
    result=scope_boundary(basin,[country])
    assert result.equals(country) and result.difference(country).is_empty


def test_clipping_preserves_source_ids_and_original_geometry():
    original=[feature(11,box(-1,0,1,2)),feature(12,box(1,0,4,2)),feature(13,box(5,5,6,6))]
    clipped,selected,repairs=clip_features(original,box(0,0,3,2),'HYBAS_ID','HydroBASINS',polygon=True)
    assert [f['properties']['HYBAS_ID']for f in clipped]==[11,12]
    assert selected==original[:2] and repairs==[]
    assert all(shape(f['geometry']).difference(box(0,0,3,2)).is_empty for f in clipped)
    assert clipped[0]['properties']['reference_feature_id']=='HydroBASINS:11'
    assert clipped[0]['properties']['geometry_derivation']=='SOURCE_INTERSECTION_WITH_KAZAKHSTAN_MANAGEMENT_SCOPE'
    assert partition_audit(clipped,box(0,0,3,2))['uncovered_area_km2']==0


def test_partition_reports_gap_overlap_and_duplicate_ids():
    data=[feature(1,box(0,0,2,1)),feature(2,box(1,0,2,1))]
    result=partition_audit(data,box(0,0,3,1))
    assert result['uncovered_area_km2']>0 and result['overlap_area_km2']>0
    with pytest.raises(ValueError,match='Duplicate'):
        clip_features([feature(1,box(0,0,1,1))]*2,box(0,0,2,2),'HYBAS_ID','HydroBASINS',polygon=True)


def test_immutable_outputs_reject_changed_content(tmp_path):
    path=tmp_path/'result.json';immutable_write(path,{'value':1});immutable_write(path,{'value':1})
    with pytest.raises(ValueError,match='immutable'):immutable_write(path,{'value':2})
    assert json.loads(path.read_text())=={'value':1}


def test_management_residual_fills_gap_without_fabricated_hydrobasins_id():
    source=[feature(1,box(0,0,1,1))]
    zones=analytical_partition(source,box(0,0,2,1))
    assert len(zones)==2 and zones[0]['properties']['zone_id']=='1'
    residual=zones[1]
    assert 'HYBAS_ID'not in residual['properties']
    assert residual['properties']['source_class']=='management_residual'
    assert residual['properties']['zone_id']=='balkhash-alakol-kz-v1:management-residual'
    assert partition_audit(zones,box(0,0,2,1))['uncovered_area_km2']==0
    assert source[0]['properties']=={'HYBAS_ID':1}
