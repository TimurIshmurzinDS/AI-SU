"""Stream source-qualified daily meteorology into existing DWH; offline by default."""
from __future__ import annotations
import argparse,csv,hashlib,json,math,os,sys
import re
from decimal import Decimal
from collections import Counter
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from sqlalchemy import MetaData,Table,select,create_engine
from sqlalchemy.engine import make_url
from src.dwh.ids import parameter_id,source_id
from scripts.ingest_kazhydromet_hydro_archive import immutable_one,digest,read
NAME='kazhydromet-public-daily-meteorology'
URL='http://ecodata.kz:3838/dm_climat_ru/'
SOURCE=source_id(NAME)
DEFAULT=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate/manifest.json'

def entity_id(code):return 'ent_kazhydromet_meteo_'+str(code)
def document_id(sha):return 'asset_kazhydromet_meteo_'+sha
def observation_payload(row,parameters,boundary_sha):
    spec=parameters[row['parameter_id']]
    if row['unit']!=spec['unit']:raise ValueError('Source unit mismatch')
    value=float(row['value'])
    if not math.isfinite(value):raise ValueError('Nonfinite observation')
    day=date.fromisoformat(row['date']);code=row['station_id'];key=row['parameter_id']
    return dict(canonical_fact_id='fact_kazhydromet_meteo_'+hashlib.sha256(f'{NAME}|{code}|{key}|{day}'.encode()).hexdigest(),
        entity_id=entity_id(code),parameter_id=spec['parameter_id'],observation_date=day,value_numeric=value,
        unit=row['unit'],domain='meteorology',canonical_metadata=dict(source_name=NAME,source_url=URL,
        source_station_code=code,source_value=row['raw_value'],boundary_sha256=boundary_sha,
        aggregation='SOURCE_PUBLISHED_DAILY_SERIES',validation_status='SOURCE_PUBLISHED_NOT_INDEPENDENTLY_VALIDATED'))

def verified_input(path,scope_manifest=None):
    manifest=read(path)
    if scope_manifest is None:
        scope=read(ROOT/'data/assessment_context/ili-balkhash-full-scope.json')
        if manifest['boundary_sha256']!=scope['boundary']['sha256']:raise ValueError('Boundary mismatch')
    else:
        from scripts.basin_analysis_scope import load_analysis_scope
        scope=load_analysis_scope(scope_manifest)
        if manifest['boundary_sha256']!=scope['boundary_sha256'] or manifest.get('scope_id')!=scope['scope_id'] or manifest.get('scope_manifest_sha256')!=digest(scope['manifest_path']):raise ValueError('Scope proof mismatch')
    for item in list(manifest['artifacts'].values())+manifest['sources']:
        if digest(ROOT/item.get('path',item.get('local_path')))!=item['sha256']:raise ValueError('Provenance hash mismatch')
    folder=path.parent;features=read(folder/'basin-meteo-stations.geojson')['features']
    stations={f['properties']['station_id']:f for f in features}
    if len(stations)!=len(features):raise ValueError('Duplicate station identity')
    if scope_manifest is not None:
        from shapely.geometry import shape
        for feature in features:
            if not scope['basin'].covers(shape(feature['geometry'])):raise ValueError('Station outside reviewed scope')
    documents={d['station_id']:d for d in manifest['sources']}
    if len(stations)!=manifest['stations'] or set(stations)!=set(documents):raise ValueError('Station inventory mismatch')
    specs={p['parameter_id']:{**p,'parameter_id':parameter_id('meteorology',p['parameter_id'])} for p in read(folder/'parameters.json')}
    def rows():
        with (folder/'daily-measurements.csv').open(encoding='utf-8-sig',newline='') as stream:
            for row in csv.DictReader(stream):
                if row['station_id'] not in stations or row['source_sha256']!=documents[row['station_id']]['sha256']:raise ValueError('Station provenance mismatch')
                yield row
    return manifest,stations,documents,specs,rows

def reconcile_whitespace(payload,existing):
    """Refresh opt-in: preserve facts across plain decimal export formatting only."""
    old=existing['canonical_metadata'];new=payload['canonical_metadata']
    if any(existing[k]!=v for k,v in payload.items() if k!='canonical_metadata') or existing.get('value_text') is not None or existing.get('value_json') is not None:
        raise ValueError('Immutable numeric/typed observation conflict')
    if old==new:return payload  # Exact original representation needs no cleaning.
    a=old.get('source_value');b=new.get('source_value');plain=r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)'
    equivalent=isinstance(a,str) and isinstance(b,str) and re.fullmatch(plain,a.strip()) and re.fullmatch(plain,b.strip()) and Decimal(a.strip())==Decimal(b.strip())
    if not equivalent or {k:v for k,v in old.items() if k!='source_value'}!={k:v for k,v in new.items() if k!='source_value'}:
        raise ValueError('Immutable source metadata conflict')
    return {**payload,'canonical_metadata':old}


def ingest(connection,stations,documents,specs,rows,boundary_sha,batch_size=5000,refresh_whitespace_only=False):
    metadata=MetaData();tables={n:Table(n,metadata,autoload_with=connection) for n in ['dim_source','dim_document','dim_entity','dim_parameter','fact_observation','fact_provenance']}
    immutable_one(connection,tables['dim_source'],dict(source_id=SOURCE,source_name=NAME,source_type='official_public_meteorological_archive',base_url=URL,metadata={'publisher':'RSE Kazhydromet'}),'source_id')
    for code,feature in stations.items():
        props=feature['properties'];name=props['archive_name']
        immutable_one(connection,tables['dim_entity'],dict(entity_id=entity_id(code),entity_type='meteorological_station',canonical_name=name,normalized_name=name.casefold().strip(),metadata={'source_namespace':NAME,'provider_station_code':code,'coordinate_source':props['coordinate_source_url'],'coordinates':feature['geometry']['coordinates'],'boundary_sha256':boundary_sha,'zone_id':props['zone_id'],'identity_basis':props['identity_basis']}),'entity_id')
    parameters={k:dict(v) for k,v in specs.items()}
    for key,spec in parameters.items():
        t=tables['dim_parameter'];existing=connection.execute(select(t).where(t.c.domain=='meteorology',t.c.parameter_name==key)).mappings().one_or_none()
        if existing:
            if existing['canonical_unit']!=spec['unit']:raise ValueError('Existing parameter unit differs')
            spec['parameter_id']=existing['parameter_id']
        else:connection.execute(t.insert(),dict(parameter_id=spec['parameter_id'],domain='meteorology',parameter_name=key,canonical_unit=spec['unit'],value_type='numeric',metadata={'source_column':spec['source_column'],'source':NAME}))
    for code,d in documents.items():
        immutable_one(connection,tables['dim_document'],dict(asset_id=document_id(d['sha256']),source_id=SOURCE,original_filename=Path(d['local_path']).name,source_url=URL,detected_format='xlsx',detected_mime_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',sha256=d['sha256'],bronze_path=d['local_path'],metadata={'station_code':code,'requested_inputs':d['requested_inputs']}),'asset_id')
    counts=Counter();batch=[]
    def flush():
        if not batch:return
        fact=tables['fact_observation'];prov=tables['fact_provenance'];ids=[p['canonical_fact_id'] for p,_ in batch]
        existing={r['canonical_fact_id']:r for r in connection.execute(select(fact).where(fact.c.canonical_fact_id.in_(ids))).mappings()}
        oldproof={(r['canonical_fact_id'],r['asset_id'],r['evidence_id']):r for r in connection.execute(select(prov).where(prov.c.canonical_fact_id.in_(ids))).mappings()}
        additions=[];proofs=[]
        for payload,proof in batch:
            key=payload['canonical_fact_id']
            if key in existing:
                if refresh_whitespace_only:payload=reconcile_whitespace(payload,existing[key])
                if any(existing[key][k]!=v for k,v in payload.items()) or existing[key].get('value_text') is not None or existing[key].get('value_json') is not None:raise ValueError('Immutable observation conflict')
                counts['existing_observations']+=1
            else:additions.append(payload);existing[key]=payload
            pk=(key,proof['asset_id'],proof['evidence_id'])
            if pk in oldproof:
                if any(oldproof[pk][k]!=v for k,v in proof.items()):raise ValueError('Immutable provenance conflict')
            else:proofs.append(proof);oldproof[pk]=proof
        if additions:connection.execute(fact.insert(),additions)
        if proofs:connection.execute(prov.insert(),proofs)
        counts['inserted_observations']+=len(additions);counts['inserted_provenance']+=len(proofs);batch.clear()
        if (counts['inserted_observations']+counts['existing_observations'])%250000==0:print(json.dumps(dict(counts)),flush=True)
    for row in rows:
        code=row['station_id'];d=documents[code]
        if code not in stations or row['source_sha256']!=d['sha256']:raise ValueError('Source station mismatch')
        payload=observation_payload(row,parameters,boundary_sha)
        proof=dict(canonical_fact_id=payload['canonical_fact_id'],asset_id=document_id(d['sha256']),source_id=SOURCE,evidence_id=f"xlsx:{code}:{row['date']}:{row['parameter_id']}",validation_score=None,metadata={'source_sha256':d['sha256'],'source_path':d['local_path'],'source_column':parameters[row['parameter_id']]['source_column'],'station_code':code,'date':row['date']})
        if refresh_whitespace_only:proof['metadata']['source_value']=row['raw_value']
        batch.append((payload,proof))
        if len(batch)>=batch_size:flush()
    flush();return dict(counts)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--manifest',type=Path,default=DEFAULT);parser.add_argument('--scope-manifest',type=Path)
    parser.add_argument('--apply',action='store_true');parser.add_argument('--check-db',action='store_true');parser.add_argument('--limit',type=int)
    parser.add_argument('--database-url-env',default='DWH_DATABASE_URL');parser.add_argument('--db-host');parser.add_argument('--db-port',type=int)
    args=parser.parse_args();manifest,stations,documents,specs,rows=verified_input(args.manifest,args.scope_manifest)
    if args.limit and not args.check_db:raise ValueError('Limit only permitted for rolled-back trial')
    summary=dict(mode='OFFLINE_VALIDATED',applied=False,source_manifest_sha256=digest(args.manifest),stations=len(stations),expected_measurements=manifest['numeric_measurements'],legacy_observations_updated=False)
    if args.apply or args.check_db:
        from dotenv import load_dotenv
        from itertools import islice
        load_dotenv(ROOT/'.env',override=False);url=make_url(os.environ[args.database_url_env])
        if args.db_host:url=url.set(host=args.db_host)
        if args.db_port:url=url.set(port=args.db_port)
        engine=create_engine(url)
        with engine.connect() as conn:
            tx=conn.begin()
            try:
                summary.update(ingest(conn,stations,documents,specs,islice(rows(),args.limit) if args.limit else rows(),manifest['boundary_sha256']))
                if args.apply:tx.commit()
                else:tx.rollback()
            except Exception:tx.rollback();raise
        engine.dispose();summary.update(mode='APPLIED' if args.apply else 'ROLLED_BACK_TRIAL',applied=args.apply,trial_limit=args.limit)
    else:
        counts=Counter()
        for row in rows():observation_payload(row,specs,manifest['boundary_sha256']);counts[row['parameter_id']]+=1
        if dict(counts)!=manifest['parameter_measurement_counts']:raise ValueError('Measurement counts mismatch')
        summary['validated_measurements']=sum(counts.values())
    output=args.manifest.parent/('dwh-ingestion.json' if args.apply else 'dwh-trial.json' if args.check_db else 'dwh-validation.json')
    output.write_text(json.dumps(summary,indent=2),encoding='utf8');print(json.dumps(summary),flush=True)
if __name__=='__main__':main()
