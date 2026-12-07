from shapely.geometry import box
from backend.analytics.meteorology_map import station_feature


def test_source_qualified_meteorology_keeps_exact_entity_and_validated_point():
    row = {'entity_id':'ent_kazhydromet_meteo_1','canonical_name':'Station A',
           'metadata':{'source_namespace':'kazhydromet-public-daily-meteorology',
                       'boundary_sha256':'reviewed','coordinates':[80,44],
                       'provider_station_code':'1','coordinate_source':'https://example.org/stations'}}
    feature = station_feature(row, 'reviewed', box(79,43,81,45))
    assert feature['canonical_entity_id'] == row['entity_id']
    assert feature['iri'].endswith('/'+row['entity_id'])
    assert feature['type'] == 'meteorological_station'
    assert feature['category_label'] == 'Метеостанция'
    assert feature['lat'] == 44 and feature['lon'] == 80
    assert station_feature(row, 'other', box(79,43,81,45)) is None
    assert station_feature(row, 'reviewed', box(1,1,2,2)) is None
    row['metadata']['coordinates'] = [float('nan'),44]
    assert station_feature(row, 'reviewed', box(79,43,81,45)) is None


def test_meteo_and_hydrological_station_names_cannot_merge():
    from backend.analytics.map_service import _same_published_facility
    meteorology = {'category':'station','type':'meteorological_station','label':'Almaty','canonical_entity_id':'meteo-1'}
    hydro = {'category':'station','type':'hydrological_station','label':'Almaty','canonical_entity_id':'hydro-1'}
    assert not _same_published_facility(meteorology, hydro)


def test_graph_publication_keeps_dwh_meteorological_type():
    from backend.analytics.map_service import _merge_dwh_and_graph_feature
    dwh={'type':'meteorological_station','category':'station','canonical_entity_id':'meteo-1'}
    graph={'type':'CanonicalEntity','category':'other','canonical_entity_id':'meteo-1'}
    merged=_merge_dwh_and_graph_feature(dwh,graph)
    assert merged['type']=='meteorological_station'
    assert merged['canonical_entity_id']=='meteo-1'

def test_reviewed_new_scope_membership_preserves_historical_station_provenance():
    row = {'entity_id':'meteo-1','canonical_name':'A','metadata':{
        'source_namespace':'kazhydromet-public-daily-meteorology',
        'boundary_sha256':'historical','coordinates':[80,44]}}
    membership={'scope_id':'balkhash-alakol-kz-v1','boundary_sha256':'new',
                'entity_id':'meteo-1','membership_basis':'POINT_IN_REVIEWED_BOUNDARY'}
    feature=station_feature(row,'new',box(79,43,81,45),membership=membership)
    assert feature['type']=='meteorological_station'
    assert row['metadata']['boundary_sha256']=='historical'
    assert station_feature(row,'new',box(79,43,81,45),membership={**membership,'entity_id':'other'}) is None
    assert station_feature(row,'new',box(79,43,81,45),membership={**membership,'boundary_sha256':'wrong'}) is None
    assert station_feature(row,'new',box(1,1,2,2),membership=membership) is None
    row['metadata']['source_namespace']='unreviewed'
    assert station_feature(row,'new',box(79,43,81,45),membership=membership) is None
