import pytest
from scripts.ingest_kazhydromet_climate import entity_id,observation_payload

def test_exact_station_identity_and_zero():
    row=dict(station_id='4327700',date='2024-01-01',parameter_id='precipitation_sum',value='0',unit='mm',raw_value='0')
    payload=observation_payload(row,{'precipitation_sum':{'unit':'mm','parameter_id':'p'}},'boundary')
    assert payload['value_numeric']==0
    assert payload['entity_id']==entity_id('4327700')
    assert entity_id('4327700')!=entity_id('4327701')
    row['unit']='cm'
    with pytest.raises(ValueError):observation_payload(row,{'precipitation_sum':{'unit':'mm','parameter_id':'p'}},'boundary')

def test_nonfinite_not_inserted():
    row=dict(station_id='1',date='2024-01-01',parameter_id='x',value='nan',unit='mm',raw_value='nan')
    with pytest.raises(ValueError):observation_payload(row,{'x':{'unit':'mm','parameter_id':'p'}},'boundary')

def test_normals_never_invent_observation_dates():
    from scripts.ingest_kazhydromet_climate_normals import payload
    row=dict(station_id='1',parameter_id='air_temperature_climatological_mean',period='annual',statistical_period='opening_through2020',value='2',unit='degC',source_table_id='table',source_station_name='Station')
    fact=payload(row)
    assert fact['observation_date'] is None
    assert fact['domain']=='meteorology_climatology'
    assert fact['canonical_metadata']['statistical_period']=='opening_through2020'

@pytest.mark.parametrize('field,value',[('value','nan'),('value','inf'),('unit','mm'),('parameter_id','unknown')])
def test_normals_reject_untrusted_values(field,value):
    from scripts.ingest_kazhydromet_climate_normals import payload
    row=dict(station_id='1',parameter_id='air_temperature_climatological_mean',period='annual',statistical_period='opening_through2020',value='2',unit='degC',source_table_id='table',source_station_name='Station')
    row[field]=value
    with pytest.raises(ValueError):payload(row)

def test_normals_boundary_and_unknown_source_rejected():
    from scripts.ingest_kazhydromet_climate_normals import validate_scope
    manifest={'boundary_sha256':'a','sources':[]}
    with pytest.raises(ValueError,match='boundary'):validate_scope(manifest,[],'b')
    with pytest.raises(ValueError,match='Unknown raw source'):validate_scope(manifest,[dict(source_sha256='x',source_path='x',source_table_id='x')],'a')

def test_real_tables_idempotency_and_immutable_conflict():
    from tests.test_ingest_kazhydromet_hydro_archive import db
    from sqlalchemy import text
    from scripts.ingest_kazhydromet_climate import ingest
    engine,metadata=db.__wrapped__()
    with engine.begin() as conn:
        for name,kind in [('canonical_name','TEXT'),('normalized_name','TEXT'),('metadata','JSON')]:conn.execute(text(f'ALTER TABLE dim_entity ADD COLUMN {name} {kind}'))
    stations={'1':{'geometry':{'coordinates':[76,43]},'properties':dict(archive_name='Station',coordinate_source_url='public',zone_id='1',identity_basis='EXACT_SOURCE_NAME')}}
    documents={'1':dict(sha256='a'*64,local_path='source.xlsx',requested_inputs={})}
    specs={'x':dict(unit='mm',parameter_id='p',source_column='Source precipitation mm')}
    row=dict(station_id='1',date='2024-01-01',parameter_id='x',value='0',unit='mm',raw_value='0',source_sha256='a'*64)
    with engine.begin() as c:first=ingest(c,stations,documents,specs,iter([row]),'boundary')
    with engine.begin() as c:second=ingest(c,stations,documents,specs,iter([row]),'boundary')
    assert first['inserted_observations']==1 and second['existing_observations']==1
    row['value']='1'
    with pytest.raises(ValueError,match='Immutable observation'):
        with engine.begin() as c:ingest(c,stations,documents,specs,iter([row]),'boundary')
