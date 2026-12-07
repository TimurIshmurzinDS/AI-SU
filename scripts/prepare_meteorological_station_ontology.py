"""Prepare an idempotent GraphDB migration preserving all unrelated ABox triples.

The existing GraphService.load also handles this change by replacing the complete
semantic named graph. This narrow migration is for incremental publication; it
must be submitted as SPARQL Update, not appended as RDF. No network calls are made.
"""
import argparse,hashlib,json,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.graph import vocab
from src.graph.config import GraphDBConfig
from src.graph.ntriples import triple
from src.graph.ontology_schema import ontology_triples

def migration_update(graph_iri):
    if not graph_iri.startswith(('http://','https://')) or any(c.isspace() or c in '<>"{}' for c in graph_iri):
        raise ValueError('A valid absolute semantic graph IRI is required')
    old=triple(vocab.BASE+'observes',vocab.RDFS+'domain',vocab.BASE+'HydrologicalStation')
    return f'DELETE DATA {{ GRAPH <{graph_iri}> {{\n{old}\n}} }};\nINSERT DATA {{ GRAPH <{graph_iri}> {{\n'+ '\n'.join(sorted(ontology_triples()))+'\n} };\n'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--graph-iri',default=GraphDBConfig.from_env().semantic_graph_iri)
    parser.add_argument('--output-dir',type=Path,default=ROOT/'output/basin-coverage/geoai-20261117/ontology')
    args=parser.parse_args();args.output_dir.mkdir(parents=True,exist_ok=True)
    update=args.output_dir/'meteorological-station-migration.ru'
    update.write_text(migration_update(args.graph_iri),encoding='utf8')
    ontology=args.output_dir/'operational-ontology.nt'
    ontology.write_text('\n'.join(sorted(ontology_triples()))+'\n',encoding='utf8')
    verify=args.output_dir/'verify-station-domain.sparql'
    verify.write_text(f'''SELECT ?domain WHERE {{ GRAPH <{args.graph_iri}> {{
      <{vocab.BASE}observes> <{vocab.RDFS}domain> ?domain .
    }} }}
''',encoding='utf8')
    result={'status':'PREPARED_NOT_APPLIED','semantic_graph_iri':args.graph_iri,
            'expected_observes_domain':vocab.BASE+'MonitoringStation',
            'removed_observes_domain':vocab.BASE+'HydrologicalStation',
            'publication_mode':'SPARQL_UPDATE_DELETE_OLD_DOMAIN_INSERT_CURRENT_TBOX',
            'preserves_unrelated_abox':True,
            'alternative':'Existing GraphService.load replaces the semantic named graph with regenerated TBox and ABox.',
            'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in (update,ontology,verify)]}
    (args.output_dir/'migration-manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result))

if __name__=='__main__':main()
