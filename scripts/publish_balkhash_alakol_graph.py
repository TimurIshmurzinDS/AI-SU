"""Additive, source-qualified projection of reviewed Kazakhstan basin references.

Existing entity/reference IRI conventions are reused. Source routing is never
promoted to observed flow, a gauge association or an engineering connection.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import quote
import requests
from rdflib import Graph,URIRef,Literal,RDF,RDFS

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.graph import vocab
from src.graph.config import GraphDBConfig
from src.graph.iris import entity_iri as entity_uri
from src.graph.hydro_topology_projection import _reference_iri
from src.orchestration.kazhydromet_hydro_refresh import immutable_json

BASE=vocab.BASE
SCOPE='balkhash-alakol-kz-v1'
GRAPH_IRI='https://aiforenergy.kz/graph/basin/'+SCOPE
DEFAULT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/dwh-scope/payload-v2.json'
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/ontology'


def digest(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(path):return json.loads(path.read_text(encoding='utf8'))
def reference_iri(value):return URIRef(_reference_iri(value))
def entity_iri(value):return URIRef(entity_uri(value))
def term(name):return URIRef(BASE+name)
def literal(value):return Literal(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')))

def verify_sources(sources,root,snapshots):
    archived={};used=[]
    for p in snapshots:
        p=p.resolve()
        if not p.is_relative_to(root):raise ValueError('Snapshot outside workspace')
        archived[digest(p)]=p
    for proof in sources:
        current=(root/proof['path']).resolve()
        if not current.is_relative_to(root):raise ValueError('Source outside workspace')
        if current.exists()and digest(current)==proof['sha256']:continue
        snapshot=archived.get(proof['sha256'])
        if snapshot is None:raise ValueError('Changed reviewed payload source: '+proof['path'])
        used.append({'original_path':proof['path'],'sha256':proof['sha256'],'snapshot_path':snapshot.relative_to(root).as_posix()})
    return used


def project(data):
    if data['scope_id']!=SCOPE:raise ValueError('Unexpected analytical scope')
    graph=Graph();scope=URIRef(vocab.ID_BASE+'analysis-scope/'+SCOPE)
    graph.add((scope,RDF.type,term('AnalysisScope')))
    graph.add((scope,RDFS.label,Literal('Balkhash-Alakol basin within Kazakhstan')))
    graph.add((scope,term('boundarySha256'),Literal(data['boundary_sha256'])))
    graph.add((scope,term('waterManagementBasin'),URIRef(vocab.ID_BASE+'water-basin/BALKHASH_ALAKOL')))
    graph.add((scope,term('scopeDefinition'),Literal('PUBLISHED_RESEARCH_MANAGEMENT_POLYGON_INTERSECTION_CARTOGRAPHIC_KAZAKHSTAN')))
    predicates={'SOURCE_NEXT_DOWN':'sourceNextDown','SOURCE_ID_HAS_REFERENCE_GEOMETRY':'sourceIdHasReferenceGeometry'}
    for name in predicates.values():
        graph.add((term(name),RDF.type,RDF.Property))
        graph.add((term(name),RDFS.comment,Literal('Source-qualified reference relation only; not measured discharge, engineering connectivity, or a hydropower potential estimate.')))
    refs={r['reference_feature_id']:r for r in data['references']}
    members={r['entity_id']:r for r in data['members']}
    if len(refs)!=len(data['references'])or len(members)!=len(data['members']):raise ValueError('Duplicate reference/member identity')
    for identifier,row in members.items():
        if row.get('evidence',{}).get('boundary_sha256')!=data['boundary_sha256']:raise ValueError('Member boundary mismatch')
        subject=entity_iri(identifier);metadata=row.get('metadata')or{}
        graph.add((subject,RDF.type,URIRef(vocab.ENTITY_CLASS_BY_TYPE.get(metadata.get('entity_type'),vocab.CANONICAL_ENTITY))))
        graph.add((subject,term('inReviewedAnalysisScope'),scope))
        graph.add((subject,term('scopeMembershipBasis'),Literal(row['membership_basis'])))
        graph.add((subject,term('scopeMembershipEvidence'),literal(row.get('evidence',{}))))
        if metadata.get('canonical_name'):graph.add((subject,RDFS.label,Literal(metadata['canonical_name'])))
        # No new point or observes/monitors assertion is inferred from membership.
    for identifier,row in refs.items():
        if row.get('scope_id')!=SCOPE or row.get('boundary_sha256')!=data['boundary_sha256']:raise ValueError('Reference scope/boundary mismatch')
        subject=reference_iri(identifier)
        graph.add((subject,RDF.type,term('SourceHydrologicalReference')))
        graph.add((subject,term('inReviewedAnalysisScope'),scope))
        for key,predicate in [('source_name','sourceName'),('source_feature_id','sourceFeatureId'),('feature_type','referenceFeatureType'),('source_sha256','sourceChecksum')]:
            if row.get(key)is not None:graph.add((subject,term(predicate),Literal(str(row[key]))))
        geometry_hash=hashlib.sha256(json.dumps(row['geometry'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        graph.add((subject,term('scopeClippedGeometrySha256'),Literal(geometry_hash)))
        graph.add((subject,term('boundarySha256'),Literal(data['boundary_sha256'])))
    edge_counts=Counter()
    for row in data['edges']:
        kind=row['predicate']
        if kind not in predicates:raise ValueError('Unsupported unreviewed graph relation: '+kind)
        evidence=row['evidence_json']
        if evidence.get('causal_inference_allowed')is not False:raise ValueError('Source relation cannot permit causal inference')
        if any(marker in str(evidence.get('match_method','')).upper()for marker in ('NEAREST','PROXIMITY','DISTANCE_ONLY')):raise ValueError('Unsupported proximity relation')
        if not evidence.get('source_sha256')or not evidence.get('source_url'):raise ValueError('Missing source proof')
        subject_id=row['subject_id'];target_id=row['object_id']
        if target_id not in refs or (subject_id not in refs if kind=='SOURCE_NEXT_DOWN'else subject_id not in members):raise ValueError('Unresolved graph endpoint')
        if kind=='SOURCE_NEXT_DOWN'and evidence.get('source_field')!='NEXT_DOWN':raise ValueError('Wrong routing source field')
        if row.get('scope_id')!=SCOPE or evidence.get('boundary_sha256')!=data['boundary_sha256']:raise ValueError('Edge scope/boundary mismatch')
        identity=hashlib.sha256(json.dumps({k:v for k,v in row.items()if k!='edge_sha256'},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if identity!=row['edge_sha256']:raise ValueError('Changed assertion identity')
        subject=reference_iri(subject_id)if kind=='SOURCE_NEXT_DOWN'else entity_iri(subject_id)
        target=reference_iri(target_id);predicate=term(predicates[kind])
        graph.add((subject,predicate,target))
        assertion=URIRef(vocab.ID_BASE+'scope-source-assertion/'+row['edge_sha256'])
        graph.add((assertion,RDF.type,term('SourceReferenceAssertion')))
        graph.add((assertion,RDF.subject,subject));graph.add((assertion,RDF.predicate,predicate));graph.add((assertion,RDF.object,target))
        graph.add((assertion,term('inReviewedAnalysisScope'),scope));graph.add((assertion,term('sourceEvidence'),literal(evidence)))
        graph.add((assertion,URIRef(vocab.PROV+'wasDerivedFrom'),URIRef(evidence['source_url'])))
        graph.add((assertion,term('sourceChecksum'),Literal(evidence['source_sha256'])))
        edge_counts[kind]+=1
    gate={'status':'NO_SUPPORTED_POTENTIAL_CHAIN_IN_REFERENCE_PROJECTION','hydropower_potential_calculated':False,
        'complete_supported_chains':0,'reference_routing_counts':dict(edge_counts),'canonical_members':len(members),'source_references':len(refs),
        'unresolved_identity_count':len(data.get('identity_conflicts',[])),
        'requirements':['Confirmed same-site identity linking plant/reach/gauge; proximity alone is insufficient.',
            'Source-backed discharge Q in m3/s with timestamp/aggregation and quality; model reference discharge is not measured flow.',
            'Source-backed usable head H in metres with datum/engineering definition; elevation alone is not hydraulic head.',
            'Compatible temporal applicability, units, operational status and explicit conversion/loss/efficiency assumptions.'],
        'limitations':['Payload is reviewed membership/reference topology, not an observation or engineering-head export.',
            'Zero supported projected chains does not mean no Q/head data exists elsewhere in DWH.',
            'Clipped reference endpoints do not prove that the intervening route remains within Kazakhstan.',
            'Unresolved identities remain in the audit artifact, outside confirmed relationship triples.']}
    return graph,gate


def verify_additive(expected,before,actual):
    expected=set(expected);before=set(before);actual=set(actual)
    if expected-actual:raise ValueError('Stored graph is missing required triples')
    if before-actual:raise ValueError('Previously stored triples were not preserved')
    return {'status':'PERSISTED_VERIFIED','required_triples':len(expected),'missing_required_triples':0,
        'prior_triples_preserved':len(before),'actual_triples':len(actual),'added_triples':len(actual-before)}


def fetch_graph(cfg):
    response=requests.post(cfg.repository_url,data={'query':f'CONSTRUCT {{?s ?p ?o}} WHERE {{GRAPH <{GRAPH_IRI}> {{?s ?p ?o}}}}','infer':'false'},headers={'Accept':'application/n-triples'},timeout=180)
    response.raise_for_status();return Graph().parse(data=response.content,format='nt'),response.content


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--payload',type=Path,default=DEFAULT);parser.add_argument('--apply',action='store_true');parser.add_argument('--verify-only',action='store_true');parser.add_argument('--source-snapshot',type=Path,action='append',default=[]);args=parser.parse_args()
    if args.apply and args.verify_only:raise ValueError('Choose apply or verify-only')
    path=args.payload.resolve()
    if not path.is_relative_to(ROOT):raise ValueError('Payload must be inside workspace')
    data=read(path)
    historical_sources=verify_sources(data['sources'],ROOT,args.source_snapshot)
    graph,gate=project(data);version=OUT/digest(path)[:20];version.mkdir(parents=True,exist_ok=True)
    text='\n'.join(sorted(graph.serialize(format='nt').splitlines()))+'\n';nt=version/'projection.nt'
    if nt.exists()and nt.read_text(encoding='utf8')!=text:raise ValueError('Projection changed under existing payload identity')
    if not nt.exists():nt.write_text(text,encoding='utf8')
    immutable_json(version/'potential-gating.json',gate)
    immutable_json(version/'unresolved-identities.json',{'identity_conflicts':data.get('identity_conflicts',[]),'unresolved_station_identities':data.get('unresolved_zero_observation_station_identities',[])})
    result={'status':'PREPARED_NOT_APPLIED','graph':GRAPH_IRI,'scope_id':SCOPE,'payload_sha256':digest(path),
        'projection_sha256':digest(nt),'required_triples':len(graph),'counts':gate['reference_routing_counts'],
        'potential_calculated':False,'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)}for p in (nt,version/'potential-gating.json',version/'unresolved-identities.json')]}
    if args.apply or args.verify_only:
        result['historical_source_proofs']=historical_sources
        cfg=GraphDBConfig.from_env();before,raw=fetch_graph(cfg);stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f');attempt=version/'attempts'/stamp;attempt.mkdir(parents=True)
        (attempt/'before.nt').write_bytes(raw)
        missing=set(graph)-set(before)
        if args.apply and missing:
            added=Graph()
            for t in missing:added.add(t)
            response=requests.post(cfg.statements_url,params={'context':'<'+GRAPH_IRI+'>'},data=added.serialize(format='nt').encode('utf8'),headers={'Content-Type':'application/n-triples'},timeout=240);response.raise_for_status()
        after,raw_after=fetch_graph(cfg);(attempt/'after.nt').write_bytes(raw_after)
        result.update(verify_additive(graph,before,after),applied=args.apply,inserted_required_triples=len(missing)if args.apply else 0,
            readback_sha256=hashlib.sha256(raw_after).hexdigest(),receipt_path=(attempt/'receipt.json').relative_to(ROOT).as_posix())
        immutable_json(attempt/'receipt.json',result)
    else:immutable_json(version/'manifest.json',result)
    print(json.dumps({k:v for k,v in result.items()if k!='artifacts'}))


if __name__=='__main__':main()
