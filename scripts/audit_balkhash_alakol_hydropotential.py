"""Read-only inventory of existing evidence; never calculate plant potential."""
import json,sys,hashlib
from pathlib import Path
from datetime import datetime,timezone
import requests
from sqlalchemy import text
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from backend.analytics.service import engine
from src.graph.config import GraphDBConfig
from src.graph.iris import entity_iri
SCOPE='balkhash-alakol-kz-v1'
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/ontology'

def main():
 queries={
 'members':"SELECT e.entity_id,e.entity_type,e.canonical_name FROM bridge_basin_scope_entity b JOIN dim_entity e USING(entity_id) WHERE b.scope_id=:scope ORDER BY e.entity_id",
 'reviewed_water_links':"SELECT l.* FROM reviewed_hpp_water_link l JOIN bridge_basin_scope_entity b ON b.entity_id=l.hpp_entity_id AND b.scope_id=:scope ORDER BY l.link_id",
 'hydrology_links':"SELECT l.* FROM bridge_hpp_hydrology_station l JOIN bridge_basin_scope_entity b ON b.entity_id=l.hpp_entity_id AND b.scope_id=:scope ORDER BY l.link_id",
 'design_evidence':"SELECT f.*,s.url,s.sha256,s.local_path FROM fact_pilot_evidence f JOIN pilot_evidence_source s USING(source_id) JOIN bridge_basin_scope_entity b ON b.entity_id=f.entity_id AND b.scope_id=:scope WHERE f.metric IN ('design_head_m','design_discharge_m3_s','dam_height_m','regulatory_minimum_release_m3_s','installed_capacity_mw') ORDER BY f.entity_id,f.metric,f.evidence_id",
 'canonical_parameters':"SELECT p.parameter_id,p.parameter_name,p.canonical_unit,p.domain,count(*) AS facts,count(f.value_numeric) AS numeric_facts,count(distinct f.entity_id) AS entities,min(f.observation_date) AS first_date,max(f.observation_date) AS last_date FROM fact_observation f JOIN dim_parameter p USING(parameter_id) JOIN bridge_basin_scope_entity b ON b.entity_id=f.entity_id AND b.scope_id=:scope WHERE p.parameter_name ~* '(discharge|head|turbine|efficiency|напор|расход)' GROUP BY p.parameter_id ORDER BY p.parameter_id",
 'overlap':"SELECT v.hpp_entity_id,v.parameter_id,v.unit,count(*) AS ambiguous_daily_groups,min(v.observation_date) AS first_date,max(v.observation_date) AS last_date FROM vw_hpp_hydrology_source_overlap v JOIN bridge_basin_scope_entity b ON b.entity_id=v.hpp_entity_id AND b.scope_id=:scope GROUP BY v.hpp_entity_id,v.parameter_id,v.unit ORDER BY 1,2,3",
 }
 result={'scope_id':SCOPE,'read_only':True,'hydropower_potential_calculated':False,'queried_at':datetime.now(timezone.utc).isoformat(),'queries':queries,'results':{}}
 with engine().connect() as c:
  c.execute(text('SET TRANSACTION READ ONLY'));c.execute(text("SET LOCAL statement_timeout='120s'"))
  for key,sql in queries.items():result['results'][key]=[dict(r)for r in c.execute(text(sql),{'scope':SCOPE}).mappings()]
 hpps=[m for m in result['results']['members']if m['entity_type']=='hydropower_plant']
 result['hpp_count']=len(hpps)
 values=' '.join('<'+entity_iri(m['entity_id'])+'>'for m in hpps)
 query='SELECT ?g ?s ?p ?o WHERE { VALUES ?s { '+values+' } GRAPH ?g { ?s ?p ?o } FILTER(isIRI(?o)) } ORDER BY ?s ?g ?p ?o'
 cfg=GraphDBConfig.from_env();r=requests.post(cfg.repository_url,data={'query':query,'infer':'false'},headers={'Accept':'application/sparql-results+json'},timeout=120);r.raise_for_status()
 result['graph_query']=query;result['existing_hpp_iri_relations']=r.json()['results']['bindings']
 result['limitations']=['Design head is not automatically time-varying usable net head.','Same-river station links do not prove turbine flow; retain their derivation/evidence.','Source-overlap groups require reconciliation before aggregation.','This inventory does not infer missing engineering links, operating efficiencies or temporal compatibility.','Scenario calculator requires explicit turbine-flow, net-head and efficiency; caller references are unverified claims.']
 OUT.mkdir(parents=True,exist_ok=True);path=OUT/('hydropotential-inventory-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'.json')
 path.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),encoding='utf8')
 print(json.dumps({'path':path.relative_to(ROOT).as_posix(),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'hpp_count':len(hpps),'counts':{k:len(v)for k,v in result['results'].items()},'graph_iri_relations':len(result['existing_hpp_iri_relations'])}))

if __name__=='__main__':main()
