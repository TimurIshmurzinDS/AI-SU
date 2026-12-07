"""Read-only check of the published meteorological stations and operational TBox."""
import argparse,hashlib,json,sys
from pathlib import Path
from rdflib import Graph,URIRef,RDFS,RDF
import requests

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from scripts.verify_china_hydropower import verify_graph
from src.graph.config import GraphDBConfig
from src.graph.ntriples import iri

BASE='https://aiforenergy.kz/ontology/'
SOURCE=ROOT/'output/basin-coverage/geoai-20261117/ontology'
OUT=ROOT/'output/basin-coverage/continuation-20261118/ontology-verification'

def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def check_station_graph(meteo,schema,actual):
    missing_meteo=set(meteo)-set(actual);missing_schema=set(schema)-set(actual)
    domains=sorted(str(v) for v in actual.objects(URIRef(BASE+'observes'),RDFS.domain))
    result={'status':'PERSISTED_VERIFIED','missing_meteorological_triples':len(missing_meteo),
        'missing_operational_schema_triples':len(missing_schema),'observes_domains':domains,
        'expected_meteorological_triples':len(meteo),'expected_operational_schema_triples':len(schema)}
    if missing_meteo or missing_schema:
        result.update(status='MISSING_REQUIRED_TRIPLES',missing_examples=[list(map(str,t)) for t in sorted(missing_meteo|missing_schema,key=str)[:20]])
    elif domains!=[BASE+'MonitoringStation']:result['status']='DOMAIN_MISMATCH'
    else:verify_graph(meteo,actual);verify_graph(schema,actual)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=OUT/'verification-readback.json');args=parser.parse_args()
    proofs=[];manifests=[]
    for name in ['meteorological-station-publication.json','migration-manifest.json']:
        path=SOURCE/name;m=json.loads(path.read_text(encoding='utf8'));manifests.append(m)
        proofs.append({'path':path.relative_to(ROOT).as_posix(),'sha256':digest(path)})
        for artifact in m['artifacts']:
            if digest(ROOT/artifact['path'])!=artifact['sha256']:raise ValueError('Original ontology source SHA differs')
            proofs.append(artifact)
    evidence=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate/station-provenance-manifest.json'
    if digest(evidence)!=manifests[0]['station_evidence_manifest_sha256']:raise ValueError('Station evidence changed')
    proofs.append({'path':evidence.relative_to(ROOT).as_posix(),'sha256':digest(evidence)})
    meteo=Graph().parse(SOURCE/'meteorological-station-entities.nt',format='nt')
    schema=Graph().parse(SOURCE/'operational-ontology.nt',format='nt')
    stations={str(s) for s in meteo.subjects(RDF.type,URIRef(BASE+'MeteorologicalStation'))}
    if len(stations)!=38 or len(meteo)!=504:raise ValueError('Original station publication cardinality differs')
    cfg=GraphDBConfig.from_env();graph=manifests[0]['graph']
    if graph!=cfg.semantic_graph_iri or graph!=manifests[1]['semantic_graph_iri']:raise ValueError('Configured ontology graph differs')
    subjects=sorted({str(s) for s,p,o in meteo}|{str(s) for s,p,o in schema})
    query='CONSTRUCT {?s ?p ?o} WHERE {GRAPH '+iri(graph)+' {?s ?p ?o} VALUES ?s {'+' '.join(map(iri,subjects))+'}}'
    response=requests.post(cfg.repository_url,data={'query':query,'infer':'false'},headers={'Accept':'application/n-triples'},timeout=60);response.raise_for_status()
    actual=Graph().parse(data=response.content,format='nt');result=check_station_graph(meteo,schema,actual)
    result.update(read_only=True,applied=False,station_count=len(stations),source_proofs=proofs,
        current_explicit_triples_in_selected_subjects=len(actual),graph=graph,
        current_readback_sha256=hashlib.sha256(response.content).hexdigest(),publication_performed=False)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.output.with_suffix('.json.tmp');temporary.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');temporary.replace(args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='source_proofs'}))
    return 0 if result['status']=='PERSISTED_VERIFIED' else 1


if __name__=='__main__':raise SystemExit(main())
