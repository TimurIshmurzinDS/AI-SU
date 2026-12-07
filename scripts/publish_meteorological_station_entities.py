"""Prepare additive station RDF; --apply requires exact committed DWH identities."""
import argparse,hashlib,json,math,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.graph import vocab
from src.graph.ntriples import triple,iri
from src.graph.config import GraphDBConfig

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def station_triples(stations,artifacts,registry_sha):
    result=set();seen=set()
    for row in stations:
        code=row['station_id'];identifier='ent_kazhydromet_meteo_'+code;s=vocab.ID_BASE+'entity/'+identifier
        if (not code.isdigit() or code in seen or row['canonical_entity_id']!=identifier or row['entity_iri']!=s or row['entity_type']!='meteorological_station' or row['ontology_class']!=vocab.ENTITY_CLASS_BY_TYPE['meteorological_station']):raise ValueError('Source-qualified station identity mismatch')
        seen.add(code);lon,lat=row['coordinates']
        if not all(math.isfinite(v) for v in [lon,lat]) or not(-180<=lon<=180 and -90<=lat<=90):raise ValueError('Invalid station coordinate')
        for p,o in [(vocab.TYPE,vocab.CANONICAL_ENTITY),(vocab.TYPE,row['ontology_class'])]:result.add(triple(s,p,o))
        metadata={'provider_station_code':code,'source_namespace':row['source_namespace'],'zone_id':row['zone_id'],'registry_sha256':registry_sha,'coordinate_source_url':'http://ecodata.kz:3838/app_persona/','code_source_url':'http://ecodata.kz:3838/dm_climat_ru/'}
        for p,o in [(vocab.ENTITY_ID,identifier),(vocab.ENTITY_TYPE,row['entity_type']),(vocab.LABEL,row['canonical_name']),(vocab.METADATA_JSON,json.dumps(metadata,sort_keys=True))]:result.add(triple(s,p,o,object_is_iri=False))
        result.add(triple(s,vocab.LATITUDE,str(lat),object_is_iri=False,datatype=vocab.XSD+'double'))
        result.add(triple(s,vocab.LONGITUDE,str(lon),object_is_iri=False,datatype=vocab.XSD+'double'))
        for artifact in artifacts:
            asset=vocab.ID_BASE+'asset/asset_station_registry_'+artifact['sha256']
            result.add(triple(s,vocab.WAS_DERIVED_FROM,asset));result.add(triple(asset,vocab.TYPE,vocab.SOURCE_ASSET))
            result.add(triple(asset,vocab.METADATA_JSON,json.dumps(artifact,sort_keys=True),object_is_iri=False))
    return sorted(result)

def additive_update(graph,triples):
    return 'INSERT DATA { GRAPH '+iri(graph)+' {\n'+'\n'.join(triples)+'\n} };\n'

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true');parser.add_argument('--climate-dir',type=Path);parser.add_argument('--output-dir',type=Path);args=parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env');cfg=GraphDBConfig.from_env()
    base=ROOT/'output/basin-coverage/geoai-20261117';climate=args.climate_dir.resolve() if args.climate_dir else base/'kazhydromet-climate';out=args.output_dir.resolve() if args.output_dir else base/'ontology'
    if args.climate_dir and (not args.output_dir or out==base/'ontology'):raise ValueError('New climate publication requires isolated ontology output')
    out.mkdir(parents=True,exist_ok=True)
    proof=climate/'station-provenance-manifest.json';manifest=json.loads(proof.read_text(encoding='utf8'))
    for item in manifest['artifacts']:
        if digest(ROOT/item['path'])!=item['sha256']:raise ValueError('Station evidence checksum mismatch')
    registry=climate/'dwh-station-identity-registry.json';stations=json.loads(registry.read_text(encoding='utf8'))
    expected=manifest.get('station_count') if args.climate_dir else 38
    if not expected or len(stations)!=expected:raise ValueError('Expected exact published station registry')
    triples=station_triples(stations,manifest['artifacts'],digest(registry))
    rdf=out/'meteorological-station-entities.nt';rdf.write_text('\n'.join(triples)+'\n',encoding='utf8')
    update=out/'meteorological-station-entities.ru';update.write_text(additive_update(cfg.semantic_graph_iri,triples),encoding='utf8')
    result={'status':'PREPARED_NOT_APPLIED','station_count':len(stations),'triple_count':len(triples),'graph':cfg.semantic_graph_iri,'station_evidence_manifest_sha256':digest(proof),'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)} for p in [rdf,update]]}
    if args.apply:
        from sqlalchemy import create_engine,MetaData,Table,select
        engine=create_engine(os.environ['DWH_DATABASE_URL'])
        with engine.connect() as conn:
            entities=Table('dim_entity',MetaData(),autoload_with=conn)
            found={r['entity_id']:r for r in conn.execute(select(entities).where(entities.c.entity_id.in_([s['canonical_entity_id'] for s in stations]))).mappings()}
            for s in stations:
                row=found.get(s['canonical_entity_id'])
                if not row or row['entity_type']!='meteorological_station' or row['canonical_name']!=s['canonical_name']:raise ValueError('Exact committed DWH station identity not available')
                metadata=row['metadata'] or {}
                if metadata.get('provider_station_code')!=s['station_id'] or metadata.get('source_namespace')!=s['source_namespace'] or metadata.get('coordinates')!=s['coordinates']:raise ValueError('Committed DWH station provenance or coordinates differ')
        engine.dispose()
        import requests
        # Back up only the station subjects being extended, never replace their graph.
        values=' '.join(iri(s['entity_iri']) for s in stations)
        response=requests.post(cfg.repository_url,data={'query':'CONSTRUCT {?s ?p ?o} WHERE {GRAPH '+iri(cfg.semantic_graph_iri)+' {?s ?p ?o} VALUES ?s {'+values+'}}','infer':'false'},headers={'Accept':'application/n-triples'},timeout=60);response.raise_for_status()
        backup=out/('meteorological-station-entities-before-'+hashlib.sha256(response.content).hexdigest()[:12]+'.nt');backup.write_bytes(response.content)
        response=requests.post(cfg.statements_url,data={'update':update.read_text(encoding='utf8')},timeout=60);response.raise_for_status()
        response=requests.post(cfg.repository_url,data={'query':'ASK { GRAPH '+iri(cfg.semantic_graph_iri)+' { '+'\n'.join(triples)+' } }','infer':'false'},headers={'Accept':'application/sparql-results+json'},timeout=60);response.raise_for_status()
        if response.json()['boolean'] is not True:raise RuntimeError('Published station triple verification failed')
        result.update(status='APPLIED_VERIFIED',dwh_station_identities_verified=len(stations),backup={'path':backup.relative_to(ROOT).as_posix(),'sha256':digest(backup)})
    (out/'meteorological-station-publication.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(json.dumps(result))

if __name__=='__main__':main()
