"""Export reviewed water-energy context and its documents into a new GeoPackage.

The live DWH is read in one repeatable-read transaction. Old package layers and
source files are preserved. Instrument time series remain in the DWH archives.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sqlalchemy import text,bindparam
from scripts.ingest_basin_geoai_context import digest

SCOPE='ili-balkhash-connected-v1'
EXCLUDED=('intersecting_building_footprints','overture_place_count')


def package_database(*args,**kwargs):
    # sqlite's own context manager commits/rolls back but does not close handles.
    return closing(sqlite3.connect(*args,**kwargs))


def canonical(row):
    return json.dumps(dict(row),sort_keys=True,ensure_ascii=False,allow_nan=False,default=str,separators=(',',':'))


def export_rows(db,name,rows,key):
    if not name.replace('_','').isalnum():raise ValueError('Invalid table name')
    db.execute(f'CREATE TABLE "{name}" (fid INTEGER PRIMARY KEY, record_key TEXT UNIQUE NOT NULL, payload_json TEXT NOT NULL)')
    db.execute('INSERT INTO gpkg_contents (table_name,data_type,identifier,description,last_change) VALUES (?,?,?,?,?)',
        (name,'attributes',name,'Exact source rows as JSON; join using canonical IDs in payload_json',datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')))
    count=0;sha=hashlib.sha256()
    for count,row in enumerate(rows,1):
        payload=canonical(row);identifier=key(row)
        db.execute(f'INSERT INTO "{name}" (record_key,payload_json) VALUES (?,?)',(identifier,payload))
        sha.update((identifier+'\n'+payload+'\n').encode())
    actual=hashlib.sha256();actual_count=0
    for identifier,payload in db.execute(f'SELECT record_key,payload_json FROM "{name}" ORDER BY fid'):
        actual_count+=1;actual.update((identifier+'\n'+payload+'\n').encode())
    if actual_count!=count or actual.digest()!=sha.digest():raise ValueError('Exact readback mismatch')
    return {'rows':count,'ordered_records_sha256':sha.hexdigest(),'exact_readback':True}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    target=args.output.resolve()
    if not target.is_relative_to(ROOT/'output') or target.exists():raise ValueError('Use a new output path inside project output')
    folder=ROOT/'output/basin-coverage/continuation-20261118/geometry-repair-v1'
    proof=json.loads((folder/'package-verification.json').read_text(encoding='utf8'))['geopackage']
    source=ROOT/proof['path']
    if digest(source)!=proof['sha256']:raise ValueError('Baseline package SHA mismatch')
    from backend.analytics.service import engine
    engine_=engine();target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_suffix('.partial.gpkg')
    if temporary.exists():raise ValueError('Prior partial output requires inspection')
    result={'scope_id':SCOPE,'source_package':proof,'tables':{},'excluded_metrics':list(EXCLUDED),
        'semantics':'Exact DWH context/documents/membership snapshot. Original geometry layers preserved. Raster values are not gauge observations. Source time series remain referenced archives, not embedded here.'}
    try:
        with engine_.connect().execution_options(isolation_level='REPEATABLE READ') as live:
            live.execute(text('SET TRANSACTION READ ONLY'))
            with package_database(source.as_uri()+'?mode=ro',uri=True) as original,package_database(temporary) as output:
                original.backup(output)
                expected_ids={'HydroBASINS:'+str(r[0]) for r in original.execute('SELECT HYBAS_ID FROM subbasins_l7_repaired_v1')}
                expected_boundary=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))['boundary']['sha256']
                actual_scope=live.execute(text('SELECT DISTINCT reference_feature_id,boundary_sha256 FROM fact_basin_geoai_context WHERE scope_id=:scope'),{'scope':SCOPE}).all()
                if len(expected_ids)!=193 or {r[0] for r in actual_scope}!=expected_ids or {r[1] for r in actual_scope}!={expected_boundary}:
                    raise ValueError('DWH context scope/193-zone identity differs')
                result.update(boundary_sha256=expected_boundary,zone_ids_verified=193)
                query=text('SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND metric NOT IN :excluded ORDER BY reference_feature_id,asset_id,metric').bindparams(bindparam('excluded',expanding=True))
                rows=live.execute(query,{'scope':SCOPE,'excluded':EXCLUDED}).mappings()
                result['tables']['water_energy_context']=export_rows(output,'water_energy_context',rows,lambda r:json.dumps([r['reference_feature_id'],r['asset_id'],r['metric']]))
                docs=text('SELECT d.* FROM dim_document d WHERE EXISTS (SELECT 1 FROM fact_basin_geoai_context c WHERE c.asset_id=d.asset_id AND c.scope_id=:scope AND c.metric NOT IN :excluded) ORDER BY d.asset_id').bindparams(bindparam('excluded',expanding=True))
                result['tables']['context_source_documents']=export_rows(output,'context_source_documents',live.execute(docs,{'scope':SCOPE,'excluded':EXCLUDED}).mappings(),lambda r:r['asset_id'])
                result['tables']['reviewed_basin_membership']=export_rows(output,'reviewed_basin_membership',live.execute(text('SELECT * FROM bridge_basin_scope_entity WHERE scope_id=:scope ORDER BY entity_id'),{'scope':SCOPE}).mappings(),lambda r:r['entity_id'])
                for table,key in [('dim_entity','entity_id'),('dim_energy_facility','entity_id'),('fact_basin_water_resource','evidence_id')]:
                    query=f'SELECT t.* FROM {table} t WHERE EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.entity_id=t.entity_id AND b.scope_id=:scope) ORDER BY t.{key}'
                    result['tables'][table]=export_rows(output,table,live.execute(text(query),{'scope':SCOPE}).mappings(),lambda r,k=key:r[k])
                water_sources='SELECT s.* FROM basin_water_source s WHERE EXISTS (SELECT 1 FROM fact_basin_water_resource f JOIN bridge_basin_scope_entity b ON b.entity_id=f.entity_id WHERE f.source_id=s.source_id AND b.scope_id=:scope) ORDER BY s.source_id'
                result['tables']['basin_water_source']=export_rows(output,'basin_water_source',live.execute(text(water_sources),{'scope':SCOPE}).mappings(),lambda r:r['source_id'])
                result['tables']['jrc_zone_months']=export_rows(output,'jrc_zone_months',live.execute(text('SELECT * FROM reviewed_basin_jrc_month WHERE scope_id=:scope ORDER BY zone_id,month,dataset_version'),{'scope':SCOPE}).mappings(),lambda r:json.dumps([r['zone_id'],r['month'],r['dataset_version']]))
                result['tables']['jrc_waterbody_months']=export_rows(output,'jrc_waterbody_months',live.execute(text('SELECT * FROM reviewed_basin_jrc_waterbody WHERE scope_id=:scope ORDER BY reference_feature_id,month,dataset_version'),{'scope':SCOPE}).mappings(),lambda r:json.dumps([r['reference_feature_id'],r['month'],r['dataset_version']]))
                audit_files=['data/assessment_context/water_energy_pipeline_catalog.json',
                    'output/basin-coverage/continuation-20261118/source-execution.json',
                    'output/basin-coverage/continuation-20261118/live-map-refresh-final/all-zone-pointer-hits.json',
                    'output/basin-coverage/continuation-20261118/parser-refresh-verification-v2.json',
                    'output/basin-coverage/continuation-20261118/gfm-missingness-audit/audit.json',
                    'output/basin-coverage/continuation-20261118/gfm-missingness-audit/native-supplement-proposal.json',
                    'output/basin-coverage/continuation-20261118/gfm-missingness-audit/supplement-readback.json',
                    'output/basin-coverage/continuation-20261118/china-hydropower/verification-readback.json',
                    'output/basin-coverage/continuation-20261118/jrc-verification/verification-readback.json',
                    'output/basin-coverage/continuation-20261118/chirps-context/dwh-readback-verification.json',
                    'output/basin-coverage/continuation-20261118/ontology-verification/verification-readback.json',
                    'output/basin-coverage/continuation-20261118/pipeline-shared-context-readback.json']
                audit_rows=[{'path':name,'sha256':digest(ROOT/name),'payload':json.loads((ROOT/name).read_text(encoding='utf8'))}for name in audit_files]
                result['tables']['source_and_scope_audits']=export_rows(output,'source_and_scope_audits',audit_rows,lambda r:r['path'])
                rdf_files=['output/basin-coverage/geoai-20261117/ontology/operational-ontology.nt',
                    'output/basin-coverage/geoai-20261117/ontology/meteorological-station-entities.nt',
                    'output/basin-coverage/continuation-20261118/china-hydropower/canonical-hydropower.nt']
                rdf_rows=[{'path':name,'sha256':digest(ROOT/name),'format':'application/n-triples','content':(ROOT/name).read_text(encoding='utf8')}for name in rdf_files]
                result['tables']['ontology_publications']=export_rows(output,'ontology_publications',rdf_rows,lambda r:r['path'])
                result['fact_observation_count']=live.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                for (name,) in original.execute('SELECT table_name FROM gpkg_contents'):
                    quoted='"'+name.replace('"','""')+'"'
                    a=original.execute('SELECT * FROM '+quoted+' ORDER BY fid');b=output.execute('SELECT * FROM '+quoted+' ORDER BY fid')
                    while True:
                        left=a.fetchmany(1000);right=b.fetchmany(1000)
                        if left!=right:raise ValueError('Original package layer changed')
                        if not left:break
                if output.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('GeoPackage integrity error')
                output.commit()
        temporary.replace(target)
        result.update(status='VERIFIED',geopackage={'path':target.relative_to(ROOT).as_posix(),'sha256':digest(target),'bytes':target.stat().st_size},generated_at=datetime.now(timezone.utc).isoformat())
        target.with_suffix('.manifest.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
        print(json.dumps(result))
    finally:engine_.dispose()


if __name__=='__main__':main()
