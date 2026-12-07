"""Add reviewed GEM source identities, aliases, RDF and qualified facility points.

Dry-run by default. Never writes observations or changes existing entities.
"""
import argparse,hashlib,json,sys
from pathlib import Path
from sqlalchemy import MetaData,Table,select,text
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.stage_china_hydropower import OUT,SHA,SOURCE,REVIEWED,digest,save

def spatial_candidates(features):
    return [f for f in features if f['properties']['location_accuracy_source']=='exact' and f['properties']['status_source_snapshot']=='operating' and not f['properties'].get('canonical_entity_id')]

def publish_registry(records,path):
    """Keep the map's canonical file projection in sync without replacing old rows."""
    raw=path.read_bytes();existing={r['entity_id']:r for r in (json.loads(line) for line in raw.decode('utf8').splitlines() if line.strip())}
    pending=[]
    for item in records:
        if item['mode']!='NEW':continue
        row=item['row'];identifier=row['entity_id']
        if identifier in existing:
            if any(existing[identifier].get(k)!=v for k,v in row.items()):raise ValueError('Registry entity differs from DWH publication')
            continue
        pending.append({**row,'aliases':[row['metadata']['name_local']],
                        'source_refs':[{'asset_id':'asset_03b311318b514317bc0600a805968890','source_name':'GEM Global Hydropower Tracker','raw_name':row['canonical_name'],'evidence_ids':[]}],
                        'status':'ACTIVE'})
    if pending:
        content=raw+(b'\n' if raw and not raw.endswith(b'\n') else b'')
        content+=''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in pending).encode('utf8')
        temporary=path.with_suffix('.continuation.tmp');temporary.write_bytes(content);temporary.replace(path)
    return len(pending)

def ingest_records(records,aliases,engine,*,apply=False):
    with engine.begin() as c:
        md=MetaData();ent=Table('dim_entity',md,autoload_with=c);alias=Table('bridge_entity_alias',md,autoload_with=c)
        pending=[]
        for item in records:
            row=item['row'];old=c.execute(select(ent).where(ent.c.entity_id==row['entity_id'])).mappings().first()
            if not old:
                if item['mode']=='REUSE':raise ValueError('Required reviewed entity missing')
                pending.append((ent,row));continue
            for key,value in row.items():
                previous=old[key]
                if isinstance(value,dict) and isinstance(previous,str):previous=json.loads(previous)
                if previous!=value:raise ValueError('Existing entity is immutable')
        for row in aliases:
            old=c.execute(select(alias).where(alias.c.alias_id==row['alias_id'])).mappings().first()
            if old:
                for key,value in row.items():
                    previous=old[key]
                    if isinstance(value,dict) and isinstance(previous,str):previous=json.loads(previous)
                    if previous!=value:raise ValueError('Existing alias is immutable')
            else:pending.append((alias,row))
        if apply:
            for table,row in pending:c.execute(table.insert(),row)
        return {'applied':apply,'pending_entities':sum(t is ent for t,_ in pending),
            'inserted_entities':sum(t is ent for t,_ in pending) if apply else 0,
            'inserted_aliases':sum(t is alias for t,_ in pending) if apply else 0}

def prepare(engine):
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf8'))
    if digest(SOURCE)!=SHA or not manifest['live_dwh_duplicate_check']:raise ValueError('Snapshot or duplicate verification missing')
    for a in manifest['artifacts']:
        if digest(ROOT/a['path'])!=a['sha256']:raise ValueError('Staged artifact changed')
    features=json.loads((OUT/'candidates.geojson').read_text(encoding='utf8'))['features']
    if len(features)!=14 or len({f['id'] for f in features})!=14:raise ValueError('Reviewed exact scope changed')
    primary=json.loads((OUT/'primary-identity-review.json').read_text(encoding='utf8'))['records'];proofs={r['gem_location_id']:r for r in primary}
    for r in primary:
        for p in r['primary_identity_corroboration']:
            if digest(ROOT/p['path'])!=p['sha256']:raise ValueError('Primary proof changed')
    with engine.connect() as c:
        source=c.execute(text('select source_id,source_url,sha256 from dim_document where asset_id=:id'),{'id':'asset_03b311318b514317bc0600a805968890'}).mappings().one()
        if source['sha256']!=SHA or source['source_url'] is not None:raise ValueError('Original manual provenance differs')
        existing={r['entity_id']:dict(r) for r in c.execute(text("select entity_id,entity_type,canonical_name,normalized_name,metadata from dim_entity where entity_type='hydropower_plant'")).mappings()}
    records=[];aliases=[]
    for f in features:
        p=f['properties'];identifier=p['proposed_entity_id'];code=p['gem_location_id']
        if p['canonical_entity_id']:
            if REVIEWED.get(code)!=identifier:raise ValueError('Unexpected reviewed identity crosswalk')
            row=existing[identifier];mode='REUSE'
        else:
            mode='NEW';metadata={**p,'source_namespace':'gem-global-hydropower-tracker','source_url':None,
                'source_origin':'EXISTING_MANUAL_IMPORT','coordinate_candidate':f['geometry'],
                'map_ready':p['location_accuracy_source']=='exact' and p['status_source_snapshot']=='operating',
                'primary_identity_review':proofs[code], 'facility_scope':'INDIVIDUAL_PLANT',
                'scope':'ili-balkhash','scope_status':'IN_SCOPE','boundary_sha256':manifest['boundary_sha256'],
                'operational_status_semantics':'Dated provider assertion, not current independently verified operation'}
            row={'entity_id':identifier,'entity_type':'hydropower_plant','canonical_name':p['name']+' ('+p['name_local']+')','normalized_name':p['name'].casefold(),'metadata':metadata}
        records.append({'mode':mode,'row':row})
        aliases.append({'alias_id':'alias_'+hashlib.sha256(('china-hpp-gem/v1:'+code).encode()).hexdigest()[:32],
            'entity_id':identifier,'alias':code,'normalized_alias':code.casefold(),'source_id':source['source_id'],
            'asset_id':'asset_03b311318b514317bc0600a805968890',
            'metadata':{'gem_location_id':code,'gem_unit_id':p['gem_unit_id'],'identity_basis':p['identity_basis'],
                'source_excel_row':p['source_excel_row'],'source_sha256':SHA,'name_local':p['name_local'],'conflicts':p['conflicts']}})
    save(OUT/'canonical-entities.json',records);save(OUT/'provider-identity-aliases.json',aliases)
    return features,records,aliases

def publish_graph(records,features,*,apply):
    sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
    from src.graph import vocab
    from src.graph.ntriples import triple,iri
    from src.graph.config import GraphDBConfig
    from rdflib import Graph
    import requests
    cfg=GraphDBConfig.from_env();triples=set();asset=vocab.ID_BASE+'asset/asset_03b311318b514317bc0600a805968890'
    triples.add(triple(asset,vocab.TYPE,vocab.SOURCE_ASSET))
    triples.add(triple(asset,vocab.METADATA_JSON,json.dumps({'source_sha256':SHA,'source_url':None,'source_origin':'EXISTING_MANUAL_IMPORT'},sort_keys=True),object_is_iri=False))
    for r in records:
        row=r['row'];s=vocab.ID_BASE+'entity/'+row['entity_id'];triples.add(triple(s,vocab.WAS_DERIVED_FROM,asset))
        if r['mode']=='REUSE':continue
        for typ in [vocab.CANONICAL_ENTITY,vocab.ENTITY_CLASS_BY_TYPE['hydropower_plant']]:triples.add(triple(s,vocab.TYPE,typ))
        for predicate,value in [(vocab.ENTITY_ID,row['entity_id']),(vocab.ENTITY_TYPE,'hydropower_plant'),(vocab.LABEL,row['canonical_name']),(vocab.METADATA_JSON,json.dumps(row['metadata'],ensure_ascii=False,sort_keys=True))]:triples.add(triple(s,predicate,value,object_is_iri=False))
    triples=sorted(triples);rdf=OUT/'canonical-hydropower.nt';rdf.write_text('\n'.join(triples)+'\n',encoding='utf8')
    query='INSERT DATA { GRAPH '+iri(cfg.semantic_graph_iri)+' {\n'+'\n'.join(triples)+'\n} };'
    (OUT/'canonical-hydropower.ru').write_text(query,encoding='utf8')
    result={'status':'PREPARED_NOT_APPLIED','triple_count':len(triples),'new_entities':sum(r['mode']=='NEW' for r in records)}
    if not apply:return result
    subjects=[vocab.ID_BASE+'entity/'+r['row']['entity_id'] for r in records]+[asset]
    construct='CONSTRUCT {?s ?p ?o} WHERE {GRAPH '+iri(cfg.semantic_graph_iri)+' {?s ?p ?o} VALUES ?s {'+' '.join(map(iri,subjects))+'}}'
    def read():
        r=requests.post(cfg.repository_url,data={'query':construct,'infer':'false'},headers={'Accept':'application/n-triples'},timeout=60);r.raise_for_status();return r.content
    before=read();backup=OUT/('ontology-before-'+hashlib.sha256(before).hexdigest()[:12]+'.nt');backup.write_bytes(before)
    old=Graph().parse(data=before,format='nt')
    r=requests.post(cfg.statements_url,data={'update':query},timeout=60);r.raise_for_status();after=Graph().parse(data=read(),format='nt');expected=Graph().parse(rdf,format='nt')
    if not set(old).issubset(set(after)) or not set(expected).issubset(set(after)):raise ValueError('Additive RDF preservation/readback failed')
    result.update(status='APPLIED_VERIFIED',existing_triples_preserved=len(old),resulting_subject_triples=len(after),backup_path=backup.relative_to(ROOT).as_posix())
    save(OUT/'ontology-ingestion.json',result);return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');args=p.parse_args()
    from backend.analytics.service import engine
    from backend.gis.spatial_representations import register_representation
    db=engine();features,records,aliases=prepare(db)
    with db.connect() as c:
        before=int(c.execute(text('select count(*) from fact_observation')).scalar_one())
        old=list(c.execute(text("select row_to_json(e)::text from dim_entity e where entity_type='hydropower_plant' order by entity_id")).scalars())
    result=ingest_records(records,aliases,db,apply=args.apply)
    result['ontology']=publish_graph(records,features,apply=args.apply)
    spatial=[]
    if args.apply:
        registry=ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl'
        backup=OUT/('canonical-registry-before-'+digest(registry)[:12]+'.jsonl')
        if not backup.exists():backup.write_bytes(registry.read_bytes())
        result['registry_entities_added']=publish_registry(records,registry)
        for f in spatial_candidates(features):
            r=f['properties'];spatial.append(register_representation(canonical_entity_iri='https://aiforenergy.kz/id/entity/'+r['proposed_entity_id'],entity_type='hpp',geometry_role='PHYSICAL_GEOMETRY',geometry=f['geometry'],source_asset_id=r['source_asset_id'],source_dataset='GEM Global Hydropower Tracker manual snapshot '+SHA[:12],source_feature_id=r['gem_location_id'],mapping_method='EXPLICIT_SOURCE_ID' if not r['canonical_entity_id'] else 'REVIEWED_IDENTITY_MATCH',identity_basis='GEM location '+r['gem_location_id']+'; '+r['identity_basis']+'; provider Location Accuracy=exact (source assertion, not survey verification); dated status='+r['status_source_snapshot'],reviewer='Codex source-identity and full-basin review 2026-11-18',supersede_existing=False))
        save(OUT/'published-spatial-records.json',spatial)
    with db.connect() as c:
        after=int(c.execute(text('select count(*) from fact_observation')).scalar_one())
        current=set(c.execute(text("select row_to_json(e)::text from dim_entity e where entity_type='hydropower_plant' order by entity_id")).scalars())
    if before!=after or not set(old).issubset(current):raise ValueError('Legacy observations/entities changed')
    result.update(observations_before=before,observations_after=after,existing_hpp_rows_preserved=len(old),physical_points_published=len(spatial),approximate_points_not_published=6,
        source_document_reused='asset_03b311318b514317bc0600a805968890',source_url_preserved_null=True)
    save(OUT/('integration-replay.json' if args.apply and result['inserted_entities']==0 else 'integration.json' if args.apply else 'integration-dry-run.json'),result)
    db.dispose();print(json.dumps(result))
if __name__=='__main__':main()
