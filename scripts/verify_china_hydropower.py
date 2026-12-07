"""Read-only source-bound verification of the existing China HPP publication."""
from __future__ import annotations
import argparse,hashlib,json,sys
from pathlib import Path
from sqlalchemy import MetaData,Table,select,text
from rdflib import Graph

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from scripts.stage_china_hydropower import OUT,SHA,REVIEWED
from scripts.ingest_china_hpp_facilities import facility_rows
from src.dwh.ids import source_id
from src.graph import vocab
from src.graph.ntriples import triple,iri

ASSET='asset_03b311318b514317bc0600a805968890'
SCOPE='ili-balkhash-connected-v1'

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def compare_rows(expected,actual,key):
    index={r[key]:r for r in actual}
    if len(index)!=len(actual) or set(index)!={r[key] for r in expected}:raise ValueError('Missing, extra or duplicate expected identities')
    for row in expected:
        if any(index[row[key]].get(k)!=v for k,v in row.items()):raise ValueError('Persisted row differs from reviewed source payload')
    return len(expected)


def prepare_local():
    manifest=read(OUT/'manifest.json');proofs=[]
    def check(p,sha=None):
        p=Path(p).resolve()
        if not p.is_relative_to(ROOT):raise ValueError('Evidence outside project')
        value=digest(p)
        if sha and value!=sha:raise ValueError('Source artifact SHA differs: '+p.name)
        proofs.append({'path':p.relative_to(ROOT).as_posix(),'sha256':value})
    check(OUT/'manifest.json')
    for item in manifest['sources']+manifest['artifacts']:check(ROOT/item['path'],item['sha256'])
    check(ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson',manifest['boundary_sha256'])
    if manifest['sources'][0]['sha256']!=SHA:raise ValueError('Wrong GEM source version')
    features=read(OUT/'candidates.geojson')['features']
    if len(features)!=14 or len({f['id'] for f in features})!=14:raise ValueError('Expected fourteen reviewed identities')
    primary=read(OUT/'primary-identity-review.json')['records'];primary_by_code={r['gem_location_id']:r for r in primary}
    check(OUT/'primary-identity-review.json')
    for record in primary:
        for p in record['primary_identity_corroboration']:check(ROOT/p['path'],p['sha256'])
    baseline={r['entity_id']:r for r in read(OUT/'existing-dwh-hpp-identities.json')}
    check(OUT/'existing-dwh-hpp-identities.json')
    saved=read(OUT/'canonical-entities.json');saved_by_id={r['row']['entity_id']:r for r in saved}
    records=[];aliases=[];src=source_id('datainfoparse-hydropower')
    for f in features:
        p=f['properties'];identifier=p['proposed_entity_id'];code=p['gem_location_id']
        if p['canonical_entity_id']:
            if REVIEWED.get(code)!=identifier:raise ValueError('Unexpected reviewed crosswalk')
            row=baseline[identifier];mode='REUSE'
            compare_rows([row],[saved_by_id[identifier]['row']],'entity_id')
        else:
            mode='NEW';metadata={**p,'source_namespace':'gem-global-hydropower-tracker','source_url':None,
                'source_origin':'EXISTING_MANUAL_IMPORT','coordinate_candidate':f['geometry'],
                'map_ready':p['location_accuracy_source']=='exact' and p['status_source_snapshot']=='operating',
                'primary_identity_review':primary_by_code[code],'facility_scope':'INDIVIDUAL_PLANT',
                'scope':'ili-balkhash','scope_status':'IN_SCOPE','boundary_sha256':manifest['boundary_sha256'],
                'operational_status_semantics':'Dated provider assertion, not current independently verified operation'}
            row={'entity_id':identifier,'entity_type':'hydropower_plant','canonical_name':p['name']+' ('+p['name_local']+')','normalized_name':p['name'].casefold(),'metadata':metadata}
            compare_rows([row],[saved_by_id[identifier]['row']],'entity_id')
        if saved_by_id[identifier]['mode']!=mode:raise ValueError('Identity mode differs')
        records.append({'mode':mode,'row':row})
        aliases.append({'alias_id':'alias_'+hashlib.sha256(('china-hpp-gem/v1:'+code).encode()).hexdigest()[:32],
            'entity_id':identifier,'alias':code,'normalized_alias':code.casefold(),'source_id':src,'asset_id':ASSET,
            'metadata':{'gem_location_id':code,'gem_unit_id':p['gem_unit_id'],'identity_basis':p['identity_basis'],
                'source_excel_row':p['source_excel_row'],'source_sha256':SHA,'name_local':p['name_local'],'conflicts':p['conflicts']}})
    facilities=facility_rows(records)
    compare_rows(aliases,read(OUT/'provider-identity-aliases.json'),'alias_id')
    compare_rows(facilities,read(OUT/'energy-facility-payload.json'),'entity_id')
    if sum(r['mode']=='NEW' for r in records)!=11:raise ValueError('Expected eleven additive identities')
    for name in ['canonical-entities.json','provider-identity-aliases.json','energy-facility-payload.json','canonical-hydropower.nt']:check(OUT/name)
    graph=expected_graph(records)
    if set(graph)!=set(Graph().parse(OUT/'canonical-hydropower.nt',format='nt')):raise ValueError('Published ontology artifact differs from source-derived triples')
    return manifest,records,aliases,facilities,graph,proofs


def verify_registry(records,path):
    rows=[json.loads(line) for line in Path(path).read_text(encoding='utf8').splitlines() if line.strip()]
    index={r['entity_id']:r for r in rows}
    if len(rows)!=len(index):raise ValueError('Duplicate registry entity IDs')
    count=0;reused_absent=[]
    for item in records:
        row=item['row'];identifier=row['entity_id']
        if item['mode']=='REUSE':
            if identifier not in index:reused_absent.append(identifier);continue
            compare_rows([row],[index[identifier]],'entity_id');continue
        expected={**row,'aliases':[row['metadata']['name_local']],'status':'ACTIVE',
            'source_refs':[{'asset_id':ASSET,'source_name':'GEM Global Hydropower Tracker','raw_name':row['canonical_name'],'evidence_ids':[]}]}
        compare_rows([expected],[index[identifier]] if identifier in index else [],'entity_id');count+=1
    return {'verified_new_registry_entities':count,'existing_dwh_only_entities':reused_absent}


def expected_graph(records):
    asset=vocab.ID_BASE+'asset/'+ASSET
    triples={triple(asset,vocab.TYPE,vocab.SOURCE_ASSET),triple(asset,vocab.METADATA_JSON,json.dumps({'source_sha256':SHA,'source_url':None,'source_origin':'EXISTING_MANUAL_IMPORT'},sort_keys=True),object_is_iri=False)}
    for item in records:
        row=item['row'];subject=vocab.ID_BASE+'entity/'+row['entity_id']
        triples.add(triple(subject,vocab.WAS_DERIVED_FROM,asset))
        if item['mode']=='REUSE':continue
        for kind in [vocab.CANONICAL_ENTITY,vocab.ENTITY_CLASS_BY_TYPE['hydropower_plant']]:triples.add(triple(subject,vocab.TYPE,kind))
        for predicate,value in [(vocab.ENTITY_ID,row['entity_id']),(vocab.ENTITY_TYPE,'hydropower_plant'),(vocab.LABEL,row['canonical_name']),(vocab.METADATA_JSON,json.dumps(row['metadata'],ensure_ascii=False,sort_keys=True))]:triples.add(triple(subject,predicate,value,object_is_iri=False))
    return Graph().parse(data='\n'.join(sorted(triples)),format='nt')


def verify_graph(expected,actual):
    if not set(expected)<=set(actual):raise ValueError('Missing or altered required ontology triples')
    return len(expected)


def verify_database(connection,records,aliases,facilities,boundary):
    if connection.dialect.name=='postgresql':connection.execute(text('SET TRANSACTION READ ONLY'))
    md=MetaData();result={}
    for name,expected,key in [('dim_entity',[r['row'] for r in records],'entity_id'),('bridge_entity_alias',aliases,'alias_id'),('dim_energy_facility',facilities,'entity_id')]:
        table=Table(name,md,autoload_with=connection)
        actual=list(connection.execute(select(table).where(table.c[key].in_([r[key] for r in expected]))).mappings())
        result[name+'_exact_rows']=compare_rows(expected,actual,key)
    doc=Table('dim_document',md,autoload_with=connection)
    actual=connection.execute(select(doc).where(doc.c.asset_id==ASSET)).mappings().one()
    if actual['sha256']!=SHA or actual['source_url'] is not None or actual['source_id']!=source_id('datainfoparse-hydropower'):raise ValueError('Original manual source provenance differs')
    ids={r['row']['entity_id'] for r in records};bridge=Table('bridge_basin_scope_entity',md,autoload_with=connection)
    members=set(connection.execute(select(bridge.c.entity_id).where(bridge.c.scope_id==SCOPE,bridge.c.boundary_sha256==boundary,bridge.c.entity_id.in_(ids))).scalars())
    if members!=ids:raise ValueError('Reviewed full-basin membership differs')
    result.update(verified_full_scope_members=len(members),source_document_verified=True,read_only=True)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=OUT/'verification-readback.json');args=parser.parse_args()
    manifest,records,aliases,facilities,expected,proofs=prepare_local()
    registry=ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl';result=verify_registry(records,registry)
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:result.update(verify_database(c,records,aliases,facilities,manifest['boundary_sha256']))
    finally:db.dispose()
    from src.graph.config import GraphDBConfig
    import requests
    cfg=GraphDBConfig.from_env();subjects=sorted({str(s) for s,p,o in expected})
    query='CONSTRUCT {?s ?p ?o} WHERE {GRAPH '+iri(cfg.semantic_graph_iri)+' {?s ?p ?o} VALUES ?s {'+' '.join(map(iri,subjects))+'}}'
    response=requests.post(cfg.repository_url,data={'query':query,'infer':'false'},headers={'Accept':'application/n-triples'},timeout=60);response.raise_for_status()
    actual=Graph().parse(data=response.content,format='nt')
    result['verified_required_rdf_triples']=verify_graph(expected,actual)
    result.update(status='PERSISTED_VERIFIED',applied=False,source_proofs=proofs,registry_sha256=digest(registry),
        boundary_sha256=manifest['boundary_sha256'],ontology_readback_sha256=hashlib.sha256(response.content).hexdigest(),
        limitations=['Existing three reviewed DWH identities are not newly registered file entities.','Dated provider capacity/status are not live operational observations.','Read-only verifier does not modify ontology, registry or DWH.'])
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.output.with_suffix('.json.tmp');temporary.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');temporary.replace(args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='source_proofs'}))


if __name__=='__main__':main()
