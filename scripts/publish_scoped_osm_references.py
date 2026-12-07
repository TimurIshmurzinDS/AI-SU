"""Add reviewed OSM source references to the existing scoped ontology, never flow."""
import argparse,json,sys,hashlib
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import requests
from rdflib import Graph,Literal,URIRef
from scripts import publish_balkhash_alakol_graph as base
from scripts.ingest_scoped_osm_references import prepare,FOLDER,verify
from sqlalchemy import MetaData,Table,text

OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/ontology/osm-source-reference'

def project(payload):
    boundaries={r['boundary_sha256'] for r in payload['references']}
    if len(boundaries)!=1:raise ValueError('Mixed source-reference boundaries')
    graph,_=base.project({'scope_id':payload['scope_id'],'boundary_sha256':next(iter(boundaries)),'references':payload['references'],'members':[],'edges':[]})
    for row in payload['references']:
        node=base.reference_iri(row['reference_feature_id']);p=row['properties']
        graph.add((node,base.term('sourceReferenceUrl'),URIRef(p['source_url'])))
        graph.add((node,base.term('sourceVersion'),Literal(p['osm_version'])))
        graph.add((node,base.term('sourceTimestamp'),Literal(p['osm_timestamp'])))
        graph.add((node,base.term('sourceLicense'),Literal(p['license'])))
        graph.add((node,base.term('scopeClippedGeometryJson'),base.literal(row['geometry'])))
        graph.add((node,base.term('sourceEvidence'),base.literal(p.get('provenance',{}))))
        graph.add((node,base.term('dwhReferenceFeatureId'),Literal(row['reference_feature_id'])))
    return graph

def run(apply=False,verify_only=False):
    payload=prepare();graph=project(payload);OUT.mkdir(parents=True,exist_ok=True)
    nt=OUT/'projection.nt';data=('\n'.join(sorted(graph.serialize(format='nt').splitlines()))+'\n').encode('utf8')
    if nt.exists() and nt.read_bytes()!=data:raise ValueError('Existing OSM projection differs')
    if not nt.exists():nt.write_bytes(data)
    result={'status':'PREPARED','scope_id':base.SCOPE,'graph':base.GRAPH_IRI,'source_references':len(payload['references']),'required_triples':len(graph),'projection_sha256':base.digest(nt),'payload_sha256':base.digest(FOLDER/'dwh/payload.json'),'confirmed_flow_edges':0,'canonical_same_as_assertions':0,'potential_calculated':False}
    if apply or verify_only:
        from backend.analytics.service import engine
        db=engine()
        with db.connect() as c:
            c.execute(text('SET TRANSACTION READ ONLY'))
            result['exact_dwh_reference_anchors']=verify(c,Table('reviewed_basin_reference_feature',MetaData(),autoload_with=c),payload)
        db.dispose()
        cfg=base.GraphDBConfig.from_env();before,raw=base.fetch_graph(cfg)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f');attempt=OUT/'attempts'/stamp;attempt.mkdir(parents=True)
        (attempt/'before.nt').write_bytes(raw);missing=set(graph)-set(before)
        if apply and missing:
            addition=Graph()
            for triple in missing:addition.add(triple)
            response=requests.post(cfg.statements_url,params={'context':'<'+base.GRAPH_IRI+'>'},data=addition.serialize(format='nt').encode('utf8'),headers={'Content-Type':'application/n-triples'},timeout=240);response.raise_for_status()
        after,raw=base.fetch_graph(cfg);(attempt/'after.nt').write_bytes(raw)
        result.update(base.verify_additive(graph,before,after),inserted_required_triples=len(missing) if apply else 0,applied=apply,receipt_path=(attempt/'receipt.json').relative_to(ROOT).as_posix())
        base.immutable_json(attempt/'receipt.json',result)
    else:base.immutable_json(OUT/'manifest.json',result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--apply',action='store_true');g.add_argument('--verify-only',action='store_true')
    print(json.dumps(run(**vars(p.parse_args()))))
