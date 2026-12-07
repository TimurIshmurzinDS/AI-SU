"""Immutable public archive ingestion into the existing six-table hydrology DWH.

Default: offline provenance verification/dry-run. --check-db performs a rolled-back
database trial. --apply commits. No schema creation or legacy observation updates.
"""
from __future__ import annotations
import argparse,csv,hashlib,json,math,os,sys
from collections import Counter
from datetime import date,datetime,timezone
from pathlib import Path
from sqlalchemy import MetaData,Table,select,create_engine
from sqlalchemy.engine import make_url

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.dwh.ids import parameter_id,source_id

NAME='kazhydromet-public-hydro-history'
URL='http://ecodata.kz:3838/app_hydro/'
SOURCE=source_id(NAME)
DEFAULT=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-hydro/manifest.json'
UNITS={'water_level':'cm','discharge':'m3/s'}

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def document_id(sha):return 'asset_kazhydromet_history_'+sha

def observation_payload(row,parameters,boundary_sha,*,reviewed_scope=None):
    if reviewed_scope not in (None,'balkhash-alakol-kz-v1'):raise ValueError('Unsupported reviewed hydro scope')
    expected='REVIEWED_WATER_MANAGEMENT_BASIN' if reviewed_scope else 'REVIEWED_CONNECTED_DRAINAGE'
    if row['scope_status']!=expected:return None
    parameter=row['parameter'];code=str(row['station_code']);day=date.fromisoformat(row['date'])
    if parameter not in UNITS or row['unit']!=UNITS[parameter]:raise ValueError('Unexpected hydrology parameter/unit')
    expected_datum='local_station_zero' if parameter=='water_level' else None
    if (row.get('datum') or None)!=expected_datum:raise ValueError('Unexpected water-level datum')
    value=float(row['value']) if row['value'] not in ('',None) else None
    if value is not None and not math.isfinite(value):raise ValueError('Nonfinite source value')
    identifier='fact_kazhydromet_history_'+hashlib.sha256(f'{NAME}|{code}|{parameter}|{day}'.encode()).hexdigest()
    return {'canonical_fact_id':identifier,'entity_id':row['canonical_entity_id'],'parameter_id':parameters[parameter],
            'observation_date':day,'value_numeric':value,'unit':row['unit'],'domain':'hydrology',
            'canonical_metadata':{'source_name':NAME,'source_url':URL,'source_station_code':code,
              'source_value':row.get('source_value') or None,'source_flag':row.get('source_flag') or None,
              'source_missing':value is None,'datum':expected_datum,'boundary_sha256':boundary_sha,
              'scope_membership':'OFFICIAL_PROVIDER_WATER_MANAGEMENT_BASIN_ASSIGNMENT' if reviewed_scope else 'EXACT_PROVIDER_CODE_IN_REVIEWED_CONNECTED_DRAINAGE',
              **({'scope_id':reviewed_scope} if reviewed_scope else {}),
              'aggregation':'SOURCE_PUBLISHED_DAILY_SERIES','measurement_basis':'processed_daily_discharge' if parameter=='discharge' else 'daily_station_level',
              'validation_status':'SOURCE_PUBLISHED_NOT_INDEPENDENTLY_VALIDATED'}}

def immutable_one(connection,table,row,key):
    existing=connection.execute(select(table).where(table.c[key]==row[key])).mappings().first()
    if existing:
        if any(existing[k]!=v for k,v in row.items()):raise ValueError(f'Immutable {table.name} conflict: {row[key]}')
        return False
    connection.execute(table.insert(),row);return True

def ingest(connection,documents,rows,boundary_sha,batch_size=500,*,reviewed_scope=None):
    metadata=MetaData()
    tables={name:Table(name,metadata,autoload_with=connection) for name in ['dim_source','dim_document','dim_entity','dim_parameter','fact_observation','fact_provenance']}
    immutable_one(connection,tables['dim_source'],{'source_id':SOURCE,'source_name':NAME,
        'source_type':'official_public_hydrological_archive','base_url':URL,
        'metadata':{'publisher':'RSE Kazhydromet','protocol':'public Shiny controls and source table arrays'}},'source_id')
    entities={r.entity_id for r in connection.execute(select(tables['dim_entity'].c.entity_id).where(tables['dim_entity'].c.entity_type=='hydrological_station'))}
    parameters={}
    for parameter,unit in UNITS.items():
        table=tables['dim_parameter']
        existing=connection.execute(select(table).where(table.c.domain=='hydrology',table.c.parameter_name==parameter)).mappings().one_or_none()
        if existing:
            if existing['canonical_unit']!=unit:raise ValueError('Existing hydrology parameter unit differs')
            parameters[parameter]=existing['parameter_id']
        else:
            parameters[parameter]=parameter_id('hydrology',parameter)
            connection.execute(table.insert(),{'parameter_id':parameters[parameter],'domain':'hydrology','parameter_name':parameter,'canonical_unit':unit,'value_type':'numeric','metadata':{'source':NAME}})
    docs={d['station_code']:d for d in documents};doc_count=0
    for d in documents:
        row={'asset_id':document_id(d['sha256']),'source_id':SOURCE,'original_filename':Path(d['path']).name,
             'source_url':d['source_url'],'detected_format':'json','detected_mime_type':'application/json',
             'sha256':d['sha256'],'bronze_path':d['path'],'metadata':{'station_code':d['station_code'],'protocol':'Shiny WebSocket request and raw response frames','content_addressed':True}}
        doc_count+=immutable_one(connection,tables['dim_document'],row,'asset_id')
    counts={'inserted_documents':doc_count,'inserted_observations':0,'existing_observations':0,'inserted_provenance':0,'source_null_rows':0,'skipped_unreviewed_rows':0}
    batch=[]
    def flush():
        if not batch:return
        fact=tables['fact_observation'];prov=tables['fact_provenance']
        ids=[p['canonical_fact_id'] for p,_ in batch]
        existing={r['canonical_fact_id']:r for r in connection.execute(select(fact).where(fact.c.canonical_fact_id.in_(ids))).mappings()}
        existing_prov={(r['canonical_fact_id'],r['asset_id'],r['evidence_id']):r for r in connection.execute(select(prov).where(prov.c.canonical_fact_id.in_(ids))).mappings()}
        additions=[];proofs=[]
        for payload,proof in batch:
            identifier=payload['canonical_fact_id']
            if identifier in existing:
                if (any(existing[identifier][k]!=v for k,v in payload.items())
                    or existing[identifier].get('value_text') is not None or existing[identifier].get('value_json') is not None):
                    raise ValueError(f'Immutable observation conflict: {identifier}')
                counts['existing_observations']+=1
            else:
                additions.append(payload);existing[identifier]=payload
            key=(identifier,proof['asset_id'],proof['evidence_id'])
            if key in existing_prov:
                if any(existing_prov[key][k]!=v for k,v in proof.items()):raise ValueError('Immutable provenance conflict')
            else:proofs.append(proof);existing_prov[key]=proof
        if additions:connection.execute(fact.insert(),additions)
        if proofs:connection.execute(prov.insert(),proofs)
        counts['inserted_observations']+=len(additions);counts['inserted_provenance']+=len(proofs);batch.clear()
    for row in rows:
        payload=observation_payload(row,parameters,boundary_sha,reviewed_scope=reviewed_scope)
        if payload is None:counts['skipped_unreviewed_rows']+=1;continue
        if payload['entity_id'] not in entities:raise ValueError('Unknown canonical hydrological station')
        d=docs.get(row['station_code'])
        if not d or row['raw_response_sha256']!=d['sha256']:raise ValueError('Raw response fingerprint does not match station')
        counts['source_null_rows']+=payload['value_numeric'] is None
        proof={'canonical_fact_id':payload['canonical_fact_id'],'asset_id':document_id(d['sha256']),'source_id':SOURCE,
               'evidence_id':f"shiny:{row['station_code']}:{row['parameter']}:{row['date']}",
               'validation_score':None,'metadata':{'source_url':URL,'source_sha256':d['sha256'],'raw_response_path':d['path'],
                  'locator':{'station_code':row['station_code'],'table':'table_1' if row['parameter']=='water_level' else 'table_2','date':row['date']},
                  'validation':'SOURCE_PUBLISHED_NOT_INDEPENDENTLY_VALIDATED'}}
        batch.append((payload,proof))
        if len(batch)>=batch_size:flush()
    flush();return counts

def verified_input(manifest_path,historical_registry=None):
    manifest=read(manifest_path)
    registry_entry=None
    if historical_registry is not None:
        entries=[p for p in manifest.get('provenance_inputs',[]) if p.get('role')=='unique_canonical_provider_codes']
        if len(entries)!=1 or digest(historical_registry)!=entries[0]['sha256']:
            raise ValueError('Historical registry does not match original manifest SHA')
        registry_entry=entries[0]
    for source in manifest['raw_sources']+manifest['artifacts']+[manifest['registry_source']]+manifest.get('provenance_inputs',[]):
        path=Path(historical_registry) if source is registry_entry else ROOT/source['path']
        if digest(path)!=source['sha256']:raise ValueError('Input provenance checksum mismatch: '+source['path'])
    scope=read(ROOT/'data/assessment_context/ili-balkhash-full-scope.json')
    if manifest['boundary_sha256']!=scope['boundary']['sha256']:raise ValueError('Reviewed boundary mismatch')
    members={m['entity_id'] for m in scope['canonical_members'] if m['entity_type']=='hydrological_station'}
    stations=read(ROOT/next(a['path'] for a in manifest['artifacts'] if a['role']=='all_station_outcome_ledger'))
    connected={s['station_code']:s['canonical_entity_id'] for s in stations if s['scope_status']=='REVIEWED_CONNECTED_DRAINAGE'}
    if not set(connected.values()).issubset(members):raise ValueError('Unreviewed station entity')
    csvpath=ROOT/next(a['path'] for a in manifest['artifacts'] if a['role']=='historical_observation_rows')
    documents=[s for s in manifest['raw_sources'] if s['station_code'] in connected]
    def rows():
        with csvpath.open(encoding='utf8',newline='') as stream:
            for row in csv.DictReader(stream):
                if row['scope_status']=='REVIEWED_CONNECTED_DRAINAGE' and connected.get(row['station_code'])!=row['canonical_entity_id']:
                    raise ValueError('Canonical provider-code mismatch')
                yield row
    return manifest,documents,rows

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--manifest',type=Path,default=DEFAULT)
    parser.add_argument('--apply',action='store_true');parser.add_argument('--check-db',action='store_true')
    parser.add_argument('--historical-registry',type=Path,help='Byte-identical registry snapshot matching the original manifest SHA; never repins evidence.')
    parser.add_argument('--database-url-env',default='DWH_DATABASE_URL');parser.add_argument('--db-host');parser.add_argument('--db-port',type=int)
    parser.add_argument('--output',type=Path,default=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-hydro/dwh-ingestion.json');args=parser.parse_args()
    manifest,documents,rows=verified_input(args.manifest,args.historical_registry)
    summary={'mode':'OFFLINE_DRY_RUN','applied':False,'source_manifest_sha256':digest(args.manifest),'source_documents':len(documents),'scope_stations':manifest['reviewed_connected_station_codes'],
             'expected_observations':sum(manifest['connected_observation_counts'].values()),'expected_nonnull':sum(manifest['connected_nonnull_observation_counts'].values()),
             'target_tables':['dim_source','dim_document','dim_entity','dim_parameter','fact_observation','fact_provenance'],
             'legacy_observations_updated':False,'unknown_station_identity_inferred':False}
    if args.historical_registry:summary['historical_registry']={'path':args.historical_registry.as_posix(),'sha256':digest(args.historical_registry),'original_manifest_preserved':True}
    if args.apply or args.check_db:
        from dotenv import load_dotenv
        load_dotenv(ROOT/'.env',override=False)
        raw=os.environ.get(args.database_url_env)
        if not raw:raise ValueError('Database URL environment variable is not configured')
        url=make_url(raw)
        if args.db_host:url=url.set(host=args.db_host)
        if args.db_port:url=url.set(port=args.db_port)
        engine=create_engine(url,connect_args={'connect_timeout':8} if url.get_backend_name()=='postgresql' else {})
        try:
            with engine.connect() as c:
                transaction=c.begin()
                try:
                    summary.update(ingest(c,documents,rows(),manifest['boundary_sha256']))
                    if args.apply:transaction.commit()
                    else:transaction.rollback()
                except Exception:transaction.rollback();raise
            summary.update(mode='APPLY' if args.apply else 'ROLLED_BACK_DATABASE_TRIAL',applied=args.apply)
        finally:engine.dispose()
    else:
        counts=Counter();nulls=0
        for row in rows():
            payload=observation_payload(row,{k:parameter_id('hydrology',k) for k in UNITS},manifest['boundary_sha256'])
            if payload:counts[row['parameter']]+=1;nulls+=payload['value_numeric'] is None
        if dict(counts)!=manifest['connected_observation_counts']:raise ValueError('Publication row counts differ')
        summary.update(verified_observations=sum(counts.values()),source_null_rows=nulls,database_conflicts_checked=False)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8');print(json.dumps(summary))

if __name__=='__main__':main()
