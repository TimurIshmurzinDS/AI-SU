"""Register verified spatial assets and zone context in the existing DWH.

No canonical entities or instrument observations are invented from raster cells.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
from sqlalchemy import MetaData, Table, Column, Text, Float, ForeignKeyConstraint, JSON, select, inspect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
SOURCE_ID='ili-balkhash-geoai-context-v1'


def source_descriptor(scope_id):
    if scope_id=='balkhash-alakol-kz-v1':
        return {'source_id':'balkhash-alakol-kz-geoai-context-v1','source_name':'Balkhash–Alakol Kazakhstan verified GeoAI context',
                'source_type':'DERIVED_SPATIAL_CONTEXT','base_url':'https://dataspace.copernicus.eu/',
                'metadata':{'semantics':'Source assets and grid-derived context, not direct station observations'}}
    return {'source_id':SOURCE_ID,'source_name':'Ili–Balkhash verified GeoAI context','source_type':'DERIVED_SPATIAL_CONTEXT',
            'base_url':'https://dataspace.copernicus.eu/','metadata':{'semantics':'Source assets and grid-derived context, not direct station observations'}}


def digest(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def validate(payload,root):
    root=Path(root).resolve();assets={}
    for a in payload['assets']:
        p=(root/a['path']).resolve()
        if not p.is_relative_to(root) or not p.is_file() or digest(p)!=a['sha256']:
            raise ValueError('Asset checksum/path mismatch')
        if a['asset_id'] in assets:raise ValueError('Duplicate asset')
        assets[a['asset_id']]=a
    seen=set()
    for r in payload['records']:
        key=(r['reference_feature_id'],r['asset_id'],r['metric'])
        if key in seen:raise ValueError('Duplicate context key')
        seen.add(key)
        if r['asset_id'] not in assets:raise ValueError('Unknown context asset')
        v=r['value_numeric']
        if v is not None and (isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v)):
            raise ValueError('Nonfinite context')
        if not r['unit'] or not r['metadata']:raise ValueError('Missing context semantics')
        if v is not None and r['unit']=='fraction' and not 0<=v<=1:raise ValueError('Invalid fraction')
        if v is not None and r['unit'] in {'source_records','km2_sampled_300m'} and v<0:raise ValueError('Negative count/area')
        if v is not None and r['unit']=='source_records' and int(v)!=v:raise ValueError('Noninteger record count')
    return assets


def ingest(payload,engine,*,root=ROOT,apply=False):
    assets=validate(payload,root)
    with engine.begin() as c:
        md=MetaData()
        source=Table('dim_source',md,autoload_with=c)
        document=Table('dim_document',md,autoload_with=c)
        reference=Table('reviewed_basin_reference_feature',md,autoload_with=c)
        refs={r.reference_feature_id:r.boundary_sha256 for r in c.execute(select(reference.c.reference_feature_id,reference.c.boundary_sha256).where(reference.c.scope_id==payload['scope_id']))}
        for r in payload['records']:
            if r['reference_feature_id'] not in refs:raise ValueError('Unknown reviewed reference')
            if refs[r['reference_feature_id']]!=payload['boundary_sha256']:raise ValueError('Reference boundary mismatch')
        context=Table('fact_basin_geoai_context',md,
            Column('scope_id',Text,primary_key=True),Column('reference_feature_id',Text,primary_key=True),
            Column('asset_id',Text,primary_key=True),Column('metric',Text,primary_key=True),
            Column('value_numeric',Float),Column('unit',Text,nullable=False),
            Column('boundary_sha256',Text,nullable=False),Column('metadata',JSON,nullable=False),
            ForeignKeyConstraint(['scope_id','reference_feature_id'],['reviewed_basin_reference_feature.scope_id','reviewed_basin_reference_feature.reference_feature_id']),
            ForeignKeyConstraint(['asset_id'],['dim_document.asset_id']))
        exists=inspect(c).has_table(context.name)
        context_keys=('scope_id','reference_feature_id','asset_id','metric')
        existing_context={}
        if exists:
            query=select(context).where(context.c.scope_id==payload['scope_id'],context.c.asset_id.in_(list(assets)))
            existing_context={tuple(row[k] for k in context_keys):row for row in c.execute(query).mappings()}
        candidates=[]
        src=source_descriptor(payload['scope_id'])
        candidates.append((source,['source_id'],src))
        for a in assets.values():
            candidates.append((document,['asset_id'],{'asset_id':a['asset_id'],'source_id':src['source_id'],
                'original_filename':Path(a['path']).name,'source_url':a['source_url'],
                'detected_format':Path(a['path']).suffix.lstrip('.'),'sha256':a['sha256'],'bronze_path':a['path'],
                'metadata':{**a['metadata'],'boundary_sha256':payload['boundary_sha256'],'artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}))
        for r in payload['records']:
            candidates.append((context,['scope_id','reference_feature_id','asset_id','metric'],
                {**r,'scope_id':payload['scope_id'],'boundary_sha256':payload['boundary_sha256']}))
        pending=[]
        for table,keys,row in candidates:
            old=(existing_context.get(tuple(row[k] for k in context_keys)) if table is context else
                 c.execute(select(table).where(*[table.c[k]==row[k] for k in keys])).mappings().first())
            if old:
                for k,v in row.items():
                    previous=old[k]
                    if isinstance(v,dict) and isinstance(previous,str):previous=json.loads(previous)
                    if previous!=v:raise ValueError(f'Existing {table.name} row is immutable')
            else:pending.append((table,row))
        if apply:
            context.create(c,checkfirst=True)
            for table in (source,document,context):
                rows=[r for t,r in pending if t is table]
                for start in range(0,len(rows),500):c.execute(table.insert(),rows[start:start+500])
        return {'applied':apply,'assets':len(assets),'context_records':len(payload['records']),
                'inserted_context':sum(t is context for t,_ in pending) if apply else 0}


def prepare(root=ROOT):
    root=Path(root);folder=root/'output/basin-coverage/geoai-20261117/package'
    package=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    expected={r['path']:r['sha256'] for r in package['new_raster_layers']}
    for key in ('geopackage','microsoft_buildings','gba_buildings'):
        expected[package[key]['path']]=package[key]['sha256']
    summary=package['zone_summary']
    if digest(folder/summary['path'])!=summary['sha256']:raise ValueError('Zone summary checksum mismatch')
    assets=[];by_name={}
    sources={
      'dem-basin-300m.tif':'https://registry.opendata.aws/copernicus-dem/',
      'landcover-basin-300m.tif':'https://esa-worldcover.org/',
      'sentinel2-rgb-basin-300m.tif':'https://dataspace.copernicus.eu/',
      'ili-balkhash-full-basin.gpkg':'https://docs.overturemaps.org/attribution/',
      'microsoft-building-footprints.gpkg':'https://github.com/microsoft/GlobalMLBuildingFootprints',
      'gba-odbl-building-footprints.gpkg':'https://huggingface.co/datasets/zhu-xlab/GBA.ODbLPolygon'}
    for name,url in sources.items():
        p=folder/name;sha=digest(p)
        if sha!=expected[name]:raise ValueError('Packaged asset checksum mismatch')
        identifier='asset_'+sha[:32];by_name[name]=identifier
        assets.append({'asset_id':identifier,'path':p.relative_to(root).as_posix(),'sha256':sha,'source_url':url,
          'metadata':{'package_boundary_sha256':package['boundary_sha256'],'package_manifest_path':(folder/'manifest.json').relative_to(root).as_posix(),
           'source_files_remain_separate':True,'observational_completeness':False}})
    records=[]
    with (folder/summary['path']).open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            for key,raw in row.items():
                if key.startswith('dem_'):asset='dem-basin-300m.tif';unit='fraction' if key.endswith('fraction') else 'm'
                elif key.startswith('lc_') or key=='landcover_valid_fraction':asset='landcover-basin-300m.tif';unit='fraction' if key.endswith('fraction') else 'km2_sampled_300m'
                elif key=='rgb_available_fraction':asset='sentinel2-rgb-basin-300m.tif';unit='fraction'
                elif key=='overture_place_count':asset='ili-balkhash-full-basin.gpkg';unit='source_records'
                else:continue
                records.append({'reference_feature_id':'HydroBASINS:'+row['HYBAS_ID'],'asset_id':by_name[asset],
                  'metric':key,'value_numeric':float(raw) if raw else None,'unit':unit,
                  'metadata':{'measurement_basis':'GRID_DERIVED_OR_SOURCE_INVENTORY_CONTEXT','resolution_m':300 if unit!='source_records' else None,
                    'causal_inference_allowed':False,'completeness_not_accuracy':True}})
    if len({r['reference_feature_id'] for r in records})!=summary['records']:raise ValueError('Zone summary count mismatch')
    for name,asset in [('microsoft-buildings-manifest.json','microsoft-building-footprints.gpkg'),('gba-buildings-manifest.json','gba-odbl-building-footprints.gpkg')]:
        key='microsoft_buildings' if name.startswith('microsoft') else 'gba_buildings'
        if digest(folder/name)!=package[key]['manifest_sha256']:raise ValueError('Building manifest checksum mismatch')
        data=json.loads((folder/name).read_text(encoding='utf-8'))
        if data['boundary_sha256']!=package['boundary_sha256']:raise ValueError('Building boundary mismatch')
        for row in data['zones']:
            records.append({'reference_feature_id':'HydroBASINS:'+row['zone_id'],'asset_id':by_name[asset],
              'metric':'intersecting_building_footprints','value_numeric':row['intersecting_building_footprints'],'unit':'source_records',
              'metadata':{'measurement_basis':'SOURCE_INVENTORY_CONTEXT','cross_source_deduplication':False,'census_completeness':None,'zone_counts_overlap':True}})
    return {'scope_id':'ili-balkhash-connected-v1','boundary_sha256':package['boundary_sha256'],'assets':assets,'records':records}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--check-db',action='store_true');args=p.parse_args()
    payload=prepare();validate(payload,ROOT)
    target=ROOT/'data/assessment_context/ili_balkhash_geoai_context.json'
    target.write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    result={'status':'VERIFIED_IMPORT_READY','assets':len(payload['assets']),'context_records':len(payload['records']),'applied':False}
    if args.apply or args.check_db:
        from backend.analytics.service import engine
        db=engine()
        try:result=ingest(payload,db,apply=args.apply)
        finally:db.dispose()
    print(json.dumps(result))


if __name__=='__main__':main()
