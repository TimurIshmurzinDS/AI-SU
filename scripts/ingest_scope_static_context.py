"""Prepare checked raster publications for the existing immutable context loader."""
import argparse,hashlib,json
from pathlib import Path
from sqlalchemy import MetaData,Table,select
from scripts.basin_analysis_scope import load_analysis_scope,ROOT
from scripts.ingest_basin_geoai_context import digest,ingest,validate,source_descriptor
from scripts.ingest_water_energy_context import esri_metrics,water_index_metrics


def reference_id(identifier):
    return 'HydroBASINS:'+identifier if identifier.isdigit() else identifier


def zone_rows(rows,ids,aggregate_id):
    rows=[r for r in rows if r['zone_id']!=aggregate_id]
    if len(rows)!=len(ids) or {r['zone_id'] for r in rows}!=ids:raise ValueError('Missing, duplicate or foreign zone rows')
    return rows


def metrics(kind,row):
    if kind=='esri':return esri_metrics(row)
    if kind in ('hls','landsat'):return water_index_metrics(row)
    if kind=='worldcover':
        return {'landcover_valid_fraction':(row['valid_fraction'],'fraction'),**{
            f'lc_{code}_sample_km2':(row['class_grid_area_km2'].get(str(code),0) if row['valid_pixels'] else None,'km2_sampled_300m')
            for code in (10,20,30,40,50,60,70,80,90,95,100)}}
    if kind not in ('dem','nasadem'):raise ValueError('Unknown raster product')
    return {f'{kind}_{key}':(row[key],'fraction' if key=='valid_fraction' else 'm')
            for key in ('mean_elevation_m','min_elevation_m','max_elevation_m','valid_fraction')}


def immutable_json(path,data):
    content=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
    if path.exists() and path.read_text(encoding='utf8')!=content:raise ValueError('Immutable output differs: '+str(path))
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():path.write_text(content,encoding='utf8')


def prepare(scope_manifest,manifest_path,kind):
    scope=load_analysis_scope(scope_manifest);path=Path(manifest_path).resolve();data=json.loads(path.read_text(encoding='utf8'))
    if data.get('scope_id')!=scope['scope_id'] or data['boundary_sha256']!=scope['boundary_sha256'] or data['zones_sha256']!=digest(scope['zones_path']):
        raise ValueError('Raster scope/geometry mismatch')
    sources=data['sources']+data.get('artifacts',[])
    for proof in sources:
        p=(ROOT/proof.get('path',proof.get('local_path'))).resolve()
        if not p.is_relative_to(ROOT) or digest(p)!=proof['sha256']:raise ValueError('Source/artifact checksum mismatch')
    rows=zone_rows(data['records'],set(scope['zone_ids']),scope['aggregate_id'])
    if kind in ('hls','landsat'):
        raster=next(a for a in data['artifacts'] if a['role']=='mndwi');raster_path=raster['path'];sha=raster['sha256']
    else:raster_path=data['raster_path'];sha=data['raster_sha256']
    if digest(ROOT/raster_path)!=sha:raise ValueError('Raster checksum mismatch')
    year=data.get('year');start=data.get('period_start');end=data.get('period_end')
    if kind=='esri':start=f'{year}-01-01';end=f'{year}-12-31'
    if kind=='worldcover':start='2021-01-01';end='2021-12-31'
    if kind=='nasadem':start='2000-02-11';end='2000-02-22'
    url=data.get('source_url') or ('https://registry.opendata.aws/copernicus-dem/' if kind=='dem' else 'https://esa-worldcover.org/')
    identity=[scope['scope_id'],scope['boundary_sha256'],kind,start,end,'nearest300-v1' if kind!='dem' else 'bilinear300-v1']
    aid='asset_scope_'+hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()[:32]
    common={'dataset_label':data.get('dataset_label',data['dataset']),'source_manifest_path':path.relative_to(ROOT).as_posix(),
            'source_manifest_sha256':digest(path),'period_start':start,'period_end':end,'resolution_m':300,
            'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','limitations':data.get('limitations',[]),
            'causal_inference_allowed':False,'engineering_head_available':False,
            'display_on_map':kind!='esri' or year==2023}
    assets=[{'asset_id':aid,'path':raster_path,'sha256':sha,'source_url':url,'metadata':common}]
    records=[]
    for row in rows:
        for metric,(value,unit) in metrics(kind,row).items():
            records.append({'reference_feature_id':reference_id(row['zone_id']),'asset_id':aid,'metric':metric,
                            'value_numeric':value,'unit':unit,'metadata':{**common,'grid_pixels':row['grid_pixels'],'valid_pixels':row['valid_pixels']}})
    payload={'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'assets':assets,'records':records}
    validate(payload,ROOT);return payload


def verify(payload,db):
    """Independent SELECT comparison of full scoped records and document fields."""
    with db.connect() as c:
        md=MetaData();table=Table('fact_basin_geoai_context',md,autoload_with=c);docs=Table('dim_document',md,autoload_with=c)
        rows=c.execute(select(table).where(table.c.scope_id==payload['scope_id'],table.c.asset_id.in_([a['asset_id'] for a in payload['assets']]))).mappings().all()
        actual={(r['reference_feature_id'],r['asset_id'],r['metric']):dict(r) for r in rows}
        if len(actual)!=len(payload['records']):raise ValueError('Context cardinality mismatch')
        for row in payload['records']:
            expected={**row,'scope_id':payload['scope_id'],'boundary_sha256':payload['boundary_sha256']}
            if actual[(row['reference_feature_id'],row['asset_id'],row['metric'])]!=expected:raise ValueError('Context exact readback mismatch')
        for asset in payload['assets']:
            stored=c.execute(select(docs).where(docs.c.asset_id==asset['asset_id'])).mappings().one()
            expected={'asset_id':asset['asset_id'],'source_id':source_descriptor(payload['scope_id'])['source_id'],
                'original_filename':Path(asset['path']).name,'source_url':asset['source_url'],'detected_format':Path(asset['path']).suffix.lstrip('.'),
                'sha256':asset['sha256'],'bronze_path':asset['path'],'metadata':{**asset['metadata'],'boundary_sha256':payload['boundary_sha256'],'artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}
            if any(stored[k]!=v for k,v in expected.items()):raise ValueError('Document exact readback mismatch')
    return {'status':'EXACT_READBACK_VERIFIED','context_rows':len(actual),'documents':len(payload['assets'])}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scope-manifest',required=True);p.add_argument('--manifest',required=True)
    p.add_argument('--kind',choices=['dem','worldcover','nasadem','esri','hls','landsat'],required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    payload=prepare(a.scope_manifest,a.manifest,a.kind);out=a.output.resolve();immutable_json(out/'payload.json',payload)
    result={'status':'VERIFIED_INPUT','rows':len(payload['records']),'payload_sha256':digest(out/'payload.json')}
    if a.apply:
        from backend.analytics.service import engine
        db=engine()
        try:
            result['ingestion']=ingest(payload,db,apply=True);result['verification']=verify(payload,db)
            result['replay']=ingest(payload,db,apply=True)
            if result['replay']['inserted_context']!=0:raise ValueError('Replay inserted context')
            result['status']='APPLIED_EXACT_VERIFIED'
        finally:db.dispose()
    immutable_json(out/('ingestion.json' if a.apply else 'validation.json'),result);print(json.dumps(result))


if __name__=='__main__':main()
