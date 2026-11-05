import pytest
from scripts.link_basin_topology import build_topology


def row(source,identifier,kind,properties):
    return dict(reference_feature_id=f'{source}:{identifier}',source_feature_id=str(identifier),
        source_name=source,feature_type=kind,properties=properties,source_sha256='source',
        source_asset_id='asset',boundary_sha256='boundary')


def test_exact_hierarchy_outlet_and_unresolved_are_separate():
    rows=[row('HydroBASINS',7,'subbasin_l7',{'PFAF_ID':1234567}),
        row('HydroBASINS',12,'subbasin_l12',{'PFAF_ID':123456789012}),
        row('HydroRIVERS',1,'river_reach',{'NEXT_DOWN':2,'HYBAS_L12':12}),
        row('HydroRIVERS',2,'river_reach',{'NEXT_DOWN':0,'HYBAS_L12':12}),
        row('HydroRIVERS',3,'river_reach',{'NEXT_DOWN':999,'HYBAS_L12':999})]
    result=build_topology(rows)
    assert len(result['edges'])==4
    assert result['counts']['outlets']==1
    assert result['counts']['unresolved_next_down']==1
    assert result['counts']['unresolved_l12']==1
    assert all(e['evidence']['source_sha256']=='source' for e in result['edges'])
    assert not result['causal_inference_allowed']


def test_virtual_connection_not_surface_flow_and_cycles_rejected():
    rows=[row('HydroRIVERS',1,'river_reach',{'NEXT_DOWN':2,'ENDORHEIC':2}),
          row('HydroRIVERS',2,'river_reach',{'NEXT_DOWN':0})]
    assert build_topology(rows)['edges'][0]['predicate']=='SOURCE_VIRTUAL_DOWNSTREAM'
    rows[1]['properties']['NEXT_DOWN']=1
    with pytest.raises(ValueError,match='cycle'):build_topology(rows)


def test_ambiguous_parent_and_duplicate_source_ids_rejected():
    rows=[row('HydroBASINS',1,'subbasin_l7',{'PFAF_ID':1234567}),
          row('HydroBASINS',2,'subbasin_l7',{'PFAF_ID':1234567})]
    with pytest.raises(ValueError,match='PFAF'):build_topology(rows)
    with pytest.raises(ValueError,match='Duplicate'):build_topology([rows[0],rows[0]])


def test_geometry_disagreement_prevents_parent_link():
    from shapely.geometry import box,mapping
    parent=row('HydroBASINS',1,'subbasin_l7',{'PFAF_ID':1234567})
    child=row('HydroBASINS',2,'subbasin_l12',{'PFAF_ID':123456789012})
    parent['geometry']=mapping(box(0,0,1,1));child['geometry']=mapping(box(2,2,3,3))
    with pytest.raises(ValueError,match='geometry'):build_topology([parent,child])


def test_canonical_name_match_is_excluded_even_when_previously_validated():
    lake=row('HydroLAKES',10,'lake_polygon',{})
    bridge={'entity_id':'entity','target_reference_id':'HydroLAKES:10',
        'match_method':'UNIQUE_EXACT_CANONICAL_NAME','validation_status':'VALIDATED'}
    assert build_topology([lake],[bridge])['edges']==[]
    bridge['match_method']='STABLE_HYDROLAKES_ID'
    assert build_topology([lake],[bridge])['edges'][0]['predicate']=='SOURCE_ID_HAS_REFERENCE_GEOMETRY'
