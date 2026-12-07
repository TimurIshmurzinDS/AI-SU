from copy import deepcopy
import pytest
from scripts.verify_china_hydropower import compare_rows,verify_registry,expected_graph,verify_graph


def records():
    return [{'mode':'NEW','row':{'entity_id':'new','entity_type':'hydropower_plant','canonical_name':'Plant','normalized_name':'plant','metadata':{'name_local':'Local','status_source_snapshot':'announced'}}}]


def test_exact_rows_reject_missing_changed_and_duplicates():
    rows=[r['row'] for r in records()]
    assert compare_rows(rows,[{**rows[0],'created_at':'extra-system-field'}],'entity_id')==1
    for actual in [[],[rows[0],rows[0]],[{**rows[0],'metadata':{'status_source_snapshot':'operating'}}]]:
        with pytest.raises(ValueError):compare_rows(rows,actual,'entity_id')


def test_registry_requires_new_identity_and_keeps_provider_alias(tmp_path):
    import json
    rows=records();r=rows[0]['row'];p=tmp_path/'entities.jsonl'
    registry={**deepcopy(r),'aliases':['Local'],'status':'ACTIVE','source_refs':[{'asset_id':'asset_03b311318b514317bc0600a805968890','source_name':'GEM Global Hydropower Tracker','raw_name':'Plant','evidence_ids':[]}]}
    p.write_text(json.dumps(registry)+'\n',encoding='utf8')
    assert verify_registry(rows,p)['verified_new_registry_entities']==1
    registry['metadata']['status_source_snapshot']='operating'
    p.write_text(json.dumps(registry)+'\n',encoding='utf8')
    with pytest.raises(ValueError):verify_registry(rows,p)


def test_ontology_requires_every_expected_triple_but_allows_unrelated_additions():
    from rdflib import URIRef
    graph=expected_graph(records());actual=deepcopy(graph)
    actual.add((URIRef('urn:other'),URIRef('urn:p'),URIRef('urn:value')))
    assert verify_graph(graph,actual)==len(graph)
    actual.remove(next(iter(graph)))
    with pytest.raises(ValueError):verify_graph(graph,actual)


def test_database_readback_is_select_only_and_rejects_wrong_membership():
    from sqlalchemy import create_engine,MetaData,Table,Column,Text,JSON,event
    from scripts.verify_china_hydropower import verify_database,ASSET,SHA,SCOPE,source_id
    db=create_engine('sqlite://');md=MetaData();r=records();entity=r[0]['row']
    alias={'alias_id':'a','entity_id':'new','alias':'GEM1','metadata':{'proof':'source'}}
    facility={'entity_id':'new','facility_status':'announced','metadata':{'unit':'MW'}}
    doc={'asset_id':ASSET,'source_id':source_id('datainfoparse-hydropower'),'source_url':None,'sha256':SHA}
    membership={'entity_id':'new','scope_id':SCOPE,'boundary_sha256':'boundary'}
    tables={}
    for name,row in [('dim_entity',entity),('bridge_entity_alias',alias),('dim_energy_facility',facility),('dim_document',doc),('bridge_basin_scope_entity',membership)]:
        tables[name]=Table(name,md,*[Column(k,JSON if isinstance(v,dict) else Text) for k,v in row.items()])
    md.create_all(db)
    with db.begin() as c:
        for name,row in [('dim_entity',entity),('bridge_entity_alias',alias),('dim_energy_facility',facility),('dim_document',doc),('bridge_basin_scope_entity',membership)]:c.execute(tables[name].insert(),row)
    writes=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().split()[0].upper() in {'INSERT','UPDATE','DELETE','CREATE','DROP','ALTER'}:writes.append(statement)
    event.listen(db,'before_cursor_execute',capture)
    with db.connect() as c:result=verify_database(c,r,[alias],[facility],'boundary')
    assert result['verified_full_scope_members']==1 and writes==[]
    with db.begin() as c:c.execute(tables['bridge_basin_scope_entity'].update().values(boundary_sha256='wrong'))
    with db.connect() as c:
        with pytest.raises(ValueError,match='membership'):verify_database(c,r,[alias],[facility],'boundary')
