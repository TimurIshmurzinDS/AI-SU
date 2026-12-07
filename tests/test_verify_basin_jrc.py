import pytest
from scripts.verify_basin_jrc import validate_accounting,compare_publication_rows


def record():
    return {'zone_id':'1','month':'2024-01','grid_area_km2':10.,'observed_area_km2':0.,
        'no_observation_area_km2':10.,'observed_water_area_km2':None,'observed_dry_area_km2':None,'observed_area_fraction':0.}


def test_unobserved_is_not_dry_or_zero_water():
    row=record();validate_accounting(row)
    for changed in [dict(row,observed_water_area_km2=0),dict(row,observed_dry_area_km2=0),dict(row,no_observation_area_km2=0),dict(row,observed_area_fraction=1)]:
        with pytest.raises(ValueError):validate_accounting(changed)


def test_exact_values_metadata_and_identity_cardinality_required():
    row={**record(),'metadata_json':'{"method":"native"}'}
    assert compare_publication_rows([row],[row],('zone_id','month'))==1
    for actual in [[],[row,row],[dict(row,observed_water_area_km2=0)],[dict(row,metadata_json='{}')]]:
        with pytest.raises(ValueError):compare_publication_rows([row],actual,('zone_id','month'))


def test_database_verification_reads_without_mutation():
    from sqlalchemy import create_engine,MetaData,Table,Column,Text,Float,event
    from scripts.verify_basin_jrc import verify_database,SCOPE
    month={**record(),'scope_id':SCOPE,'dataset_version':'1.5','metadata_json':'{}'}
    water={k:v for k,v in month.items() if k not in ('zone_id','observed_dry_area_km2')}
    water.update(reference_feature_id='HydroLAKES:1',geometry_sha256='geometry')
    db=create_engine('sqlite://');md=MetaData();tables=[]
    for name,row in [('reviewed_basin_jrc_month',month),('reviewed_basin_jrc_waterbody',water)]:
        table=Table(name,md,*[Column(k,Float if k.endswith('_km2') or k.endswith('_fraction') else Text) for k in row]);tables.append((table,row))
    md.create_all(db)
    with db.begin() as c:
        for table,row in tables:
            c.execute(table.insert(),row)
            c.execute(table.insert(),dict(row,month='2024-02'))
    writes=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().split()[0].upper() in {'INSERT','UPDATE','DELETE','CREATE','DROP','ALTER'}:writes.append(statement)
    event.listen(db,'before_cursor_execute',capture)
    with db.connect() as c:result=verify_database(c,[month],[water])
    assert list(result.values())==[1,1] and writes==[]
    with db.begin() as c:c.execute(tables[1][0].delete())
    with db.connect() as c:
        with pytest.raises(ValueError):verify_database(c,[month],[water])
