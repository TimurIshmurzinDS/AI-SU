"""Import historical climate statistics without inventing daily dates."""
import argparse,csv,json,os,sys,hashlib,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_kazhydromet_climate import entity_id,immutable_one,read,digest,parameter_id,source_id
from sqlalchemy import MetaData,Table,select,create_engine
from sqlalchemy.engine import make_url
OUT=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate'
NAME='kazhydromet-climate-reference-statistics';URL='http://ecodata.kz:3838/app_persona/'
def payload(row):
    units={'air_temperature_climatological_mean':'degC','precipitation_climatological_mean_sum':'mm'}
    if row['parameter_id'] not in units or row['unit']!=units[row['parameter_id']]:raise ValueError('Unexpected climatological metric/unit')
    if not math.isfinite(float(row['value'])):raise ValueError('Nonfinite climate statistic')
    key='|'.join([NAME,row['station_id'],row['parameter_id'],row['period'],row['statistical_period']])
    return dict(canonical_fact_id='fact_kazhydromet_normals_'+hashlib.sha256(key.encode()).hexdigest(),entity_id=entity_id(row['station_id']),parameter_id=parameter_id('meteorology_climatology',row['parameter_id']),observation_date=None,value_numeric=float(row['value']),unit=row['unit'],domain='meteorology_climatology',canonical_metadata={'source':NAME,'station_code':row['station_id'],'statistical_period':row['statistical_period'],'aggregation_period':row['period'],'source_table_id':row['source_table_id'],'source_station_name':row['source_station_name'],'no_daily_date_assigned':True})
def validate_scope(manifest,rows,boundary_sha):
    if manifest['boundary_sha256']!=boundary_sha:raise ValueError('Reviewed boundary mismatch')
    sources={(s['sha256'],s['local_path'],s['table_id']) for s in manifest['sources']}
    for row in rows:
        if (row['source_sha256'],row['source_path'],row['source_table_id']) not in sources:raise ValueError('Unknown raw source')
        payload(row)
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');parser.add_argument('--db-host',default='localhost');parser.add_argument('--db-port',type=int,default=5433);args=parser.parse_args()
    manifest=read(OUT/'normals-manifest.json')
    for item in list(manifest['artifacts'].values())+[manifest['methodology']]+manifest['sources']:
        if digest(ROOT/item.get('path',item.get('local_path')))!=item['sha256']:raise ValueError('Source hash mismatch')
    rows=list(csv.DictReader((OUT/'climate-reference-statistics.csv').open(encoding='utf-8-sig')))
    validate_scope(manifest,rows,read(ROOT/'data/assessment_context/ili-balkhash-full-scope.json')['boundary']['sha256'])
    if len(rows)!=manifest['numeric_statistics']:raise ValueError('Count mismatch')
    summary={'mode':'OFFLINE_VALIDATED','statistics':len(rows),'applied':False,'manifest_sha256':digest(OUT/'normals-manifest.json')}
    if args.apply:
        from dotenv import load_dotenv
        load_dotenv(ROOT/'.env',override=False);url=make_url(os.environ['DWH_DATABASE_URL']).set(host=args.db_host,port=args.db_port);engine=create_engine(url)
        with engine.begin() as conn:
            metadata=MetaData();tables={n:Table(n,metadata,autoload_with=conn) for n in ['dim_source','dim_document','dim_entity','dim_parameter','fact_observation','fact_provenance']};sid=source_id(NAME)
            immutable_one(conn,tables['dim_source'],dict(source_id=sid,source_name=NAME,source_type='official_climatological_reference',base_url=URL,metadata={'publisher':'RSE Kazhydromet'}),'source_id')
            entities=set(conn.execute(select(tables['dim_entity'].c.entity_id).where(tables['dim_entity'].c.entity_type=='meteorological_station')).scalars())
            if not {entity_id(r['station_id']) for r in rows}.issubset(entities):raise ValueError('Daily station registry must be committed first')
            for key,unit in [('air_temperature_climatological_mean','degC'),('precipitation_climatological_mean_sum','mm')]:
                immutable_one(conn,tables['dim_parameter'],dict(parameter_id=parameter_id('meteorology_climatology',key),domain='meteorology_climatology',parameter_name=key,canonical_unit=unit,value_type='numeric',metadata={'source':NAME}),'parameter_id')
            for d in manifest['sources']:
                immutable_one(conn,tables['dim_document'],dict(asset_id='asset_kazhydromet_normals_'+d['sha256'],source_id=sid,original_filename=Path(d['local_path']).name,source_url=URL,detected_format='json',detected_mime_type='application/json',sha256=d['sha256'],bronze_path=d['local_path'],metadata={'table_id':d['table_id'],'region':d['region']}),'asset_id')
            inserted=0
            for row in rows:
                fact=payload(row);fact['canonical_metadata']['boundary_sha256']=manifest['boundary_sha256']
                existing=conn.execute(select(tables['fact_observation']).where(tables['fact_observation'].c.canonical_fact_id==fact['canonical_fact_id'])).mappings().one_or_none()
                if existing and (existing.get('value_text') is not None or existing.get('value_json') is not None):raise ValueError('Immutable observation value-kind conflict')
                inserted+=immutable_one(conn,tables['fact_observation'],fact,'canonical_fact_id')
                proof=dict(canonical_fact_id=fact['canonical_fact_id'],asset_id='asset_kazhydromet_normals_'+row['source_sha256'],source_id=sid,evidence_id=f"table:{row['source_table_id']}:{row['station_id']}:{row['period']}",validation_score=None,metadata={'source_sha256':row['source_sha256'],'source_path':row['source_path'],'methodology_sha256':manifest['methodology']['sha256']})
                table=tables['fact_provenance'];old=conn.execute(select(table).where(table.c.canonical_fact_id==proof['canonical_fact_id'],table.c.asset_id==proof['asset_id'],table.c.evidence_id==proof['evidence_id'])).mappings().one_or_none()
                if old:
                    if any(old[k]!=v for k,v in proof.items()):raise ValueError('Provenance conflict')
                else:conn.execute(table.insert(),proof)
        summary.update(mode='APPLIED',applied=True,inserted_observations=inserted);engine.dispose()
    (OUT/('normals-dwh-ingestion.json' if args.apply else 'normals-dwh-validation.json')).write_text(json.dumps(summary,indent=2),encoding='utf8');print(json.dumps(summary))
if __name__=='__main__':main()
