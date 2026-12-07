"""Versioned water-energy context imports with full artifact verification and replay."""
from pathlib import Path
import argparse
import json
import sys
import hashlib
from collections import defaultdict

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest, ingest, validate
from scripts.ingest_water_energy_context import checked_rows, water_index_metrics

BASE=ROOT/'output/basin-coverage/continuation-20261118'
PRODUCTS={'gdo':'water-sources/gdo-spi1-2024','hls':'hls-gapfill','gfm':'water-sources/gfm-june2024'}


def read(path):return json.loads(path.read_text(encoding='utf8'))


def drought_metrics(row):
    if not row['valid_cells'] and row['spi1_area_weighted_mean'] is not None:
        raise ValueError('Missing drought data cannot be zero or another numeric value')
    fraction=row['valid_fraction']
    if fraction is not None:
        if not -1e-12<=fraction<=1+1e-12:raise ValueError('Invalid area fraction')
        fraction=min(1,max(0,fraction))
    return {'gdo_spi1_area_weighted_mean':(row['spi1_area_weighted_mean'],'dimensionless'),
            'gdo_spi1_valid_fraction':(fraction,'fraction')}


def revision_metadata(data,asset_id):
    old=data['original_asset_id']
    if not data['original_values_unchanged'] or old==asset_id:
        raise ValueError('Revision must preserve original valid values and have new content')
    return {'supersedes_asset_id':old,'original_valid_values_preserved':True}


def flood_metrics(row):
    if not row['evaluable_pixels'] and any(row[k] is not None for k in ('flood_any_area_km2_sampled','flood_fraction_of_evaluable')):
        raise ValueError('No evaluable flood observations cannot mean dry land')
    return {'gfm_'+key:(row[key],'km2_sampled_300m' if key=='flood_any_area_km2_sampled' else 'fraction')
            for key in ('source_footprint_fraction','evaluable_fraction','flood_any_area_km2_sampled','flood_fraction_of_evaluable','advisory_flagged_fraction')}


def context_asset_id(product,data,artifact):
    if data.get('scope_id') not in (None,'ili-balkhash-connected-v1'):
        identity=[data['scope_id'],data['boundary_sha256'],product,
                  data.get('context_identity_namespace','native-context-v1'),artifact['role'],
                  artifact.get('period_start',data['period_start']),artifact.get('period_end',data['period_end']),
                  artifact.get('acquisition_datetime','COMPOSITE')]
        return 'asset_'+product+'_'+hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()[:32]
    namespace=data.get('context_identity_namespace')
    if namespace is None:return 'asset_'+artifact['sha256'][:32]
    expected='cems-gfm:'+data['period_start'][:7]+':native20-nearest300-qa-v1'
    if product!='gfm' or namespace!=expected:raise ValueError('Unknown versioned context identity namespace')
    # One immutable identity per product/month/algorithm/observation. A changed
    # checksum in the same period must conflict, not create duplicate context.
    identity=[namespace,artifact['role'],artifact.get('acquisition_datetime','MONTH_COMPOSITE')]
    return 'asset_gfm_'+hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()[:32]


def prepare(product,root=ROOT,*,folder=None,scope_manifest=None):
    root=Path(root).resolve();folder=(Path(folder).resolve() if folder is not None else root/'output/basin-coverage/continuation-20261118'/PRODUCTS[product])
    if not folder.is_relative_to(root):raise ValueError('Publication outside project')
    path=folder/'manifest.json';data=read(path)
    from scripts.basin_analysis_scope import load_analysis_scope
    scope=load_analysis_scope(scope_manifest,root=root)
    boundary=scope['boundary_sha256'];zonepath=scope['zones_path']
    if scope_manifest is not None and data.get('scope_id')!=scope['scope_id']:raise ValueError('Scope mismatch')
    if data['boundary_sha256']!=boundary or data['zones_sha256']!=digest(zonepath):raise ValueError('Geometry mismatch')
    ids=set(scope['zone_ids'])
    def scoped_rows(rows):
        return checked_rows([r for r in rows if r['zone_id']!=scope['aggregate_id']],ids)
    proofs=data['sources']+data['artifacts']+data.get('baseline_sources',[])+data.get('baseline_artifacts',[])
    if 'baseline_manifest' in data:proofs.append(data['baseline_manifest'])
    checked=set()
    for proof in proofs:
        p=(root/proof.get('path',proof.get('local_path'))).resolve();expected=proof['sha256']
        if not p.is_relative_to(root):raise ValueError('Artifact outside project')
        if (p,expected) not in checked:
            if digest(p)!=expected:raise ValueError('Artifact checksum mismatch: '+str(p))
            checked.add((p,expected))
    manifest_proof={'path':path.relative_to(root).as_posix(),'sha256':digest(path)}
    assets=[];records=[]
    role={'hls':'mndwi','gdo':'spi1-native-grid-basin-intersection','gfm':'flood-detection-count'}[product]
    artifacts=[a for a in data['artifacts'] if a.get('role')==role]
    if product in ('hls','gfm') and len(artifacts)!=1:raise ValueError('Expected one composite')
    if product=='gdo' and (len(artifacts)!=36 or len({a['period_start'] for a in artifacts})!=36):raise ValueError('Expected36 distinct SPI periods')
    acquisitions={}
    if product=='gfm':
        history=next(a for a in data['artifacts'] if a.get('role')=='acquisition-statistics')
        groups=defaultdict(list)
        for row in read(root/history['path']):groups[row['acquisition_datetime']].append(row)
        if len(groups)!=data['acquisitions']:raise ValueError('Acquisition history incomplete')
        archive=folder/'acquisition-context';archive.mkdir(exist_ok=True)
        for when,group in sorted(groups.items()):
            scoped_rows(group)
            p=archive/(when.replace(':','-')+'.json')
            content=json.dumps({'acquisition_datetime':when,'source_statistics_sha256':history['sha256'],'records':group},indent=2,allow_nan=False)
            if p.exists() and p.read_text(encoding='utf8')!=content:raise ValueError('Existing acquisition partition changed')
            if not p.exists():p.write_text(content,encoding='utf8')
            acquisitions[when]=group
            artifacts.append({'path':p.relative_to(root).as_posix(),'sha256':digest(p),'role':'acquisition-context',
                              'period_start':when[:10],'period_end':when[:10],'acquisition_datetime':when})
    latest=max(a.get('period_start',data['period_start']) for a in artifacts)
    for artifact in artifacts:
        aid=context_asset_id(product,data,artifact)
        start=artifact.get('period_start',data['period_start']);end=artifact.get('period_end',data['period_end'])
        common={'dataset_label':data['dataset_label'],'source_manifest_path':manifest_proof['path'],
                'source_manifest_sha256':manifest_proof['sha256'],'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT',
                'limitations':data['limitations']}
        assets.append({'asset_id':aid,'path':artifact['path'],'sha256':artifact['sha256'],
                       'source_url':data['source_url'],'metadata':{**common,'boundary_sha256':boundary}})
        when=artifact.get('acquisition_datetime')
        rows=(acquisitions[when] if when else data['records']) if product!='gdo' else [r for r in data['records'] if r['period_start']==start and r['period_end']==end]
        for row in scoped_rows(rows):
            metadata={**common,'period_start':start,'period_end':end,'display_on_map':not when if product=='gfm' else start==latest}
            if product=='hls':
                values=water_index_metrics(row)
                metadata.update(revision_metadata(data,aid),resolution_m=data['resolution_m'],
                                source_footprint_fraction=row['source_footprint_fraction'],valid_pixels=row['valid_pixels'],grid_pixels=row['grid_pixels'])
            elif product=='gdo':
                values=drought_metrics(row)
                metadata.update(baseline_period=data['baseline_period'],native_resolution_degrees=data['native_resolution_degrees'],
                                aggregation=data['method'],source_frequency=data['source_frequency'],valid_cells=row['valid_cells'],
                                valid_intersection_area_km2=row['valid_intersection_area_km2'],zone_area_km2=row['zone_area_km2'],
                                source_period_start_tag=row['source_period_start_tag'],source_period_end_tag=row['source_period_end_tag'],
                                period_semantics=row['period_semantics'])
            else:
                values=flood_metrics(row)
                metadata.update(resolution_m=data['analysis_resolution_m'],native_resolution_m=data['native_resolution_m'],
                                quality_rule=data['quality_rule'],acquisitions=1 if when else data['acquisitions'],
                                grid_pixels=row['grid_pixels'],evaluable_pixels=row['evaluable_pixels'],
                                evaluable_acquisition_pixel_count=row['evaluable_acquisition_pixel_count'],
                                flood_acquisition_pixel_count=row['flood_acquisition_pixel_count'])
                if when:metadata.update(acquisition_datetime=when,period_semantics='Single acquisition timestamp, not a daily average')
            for metric,(value,unit) in values.items():
                identifier=str(row['zone_id'])
                records.append({'reference_feature_id':('HydroBASINS:'+identifier if identifier.isdigit() else identifier),'asset_id':aid,'metric':metric,
                                'value_numeric':value,'unit':unit,'metadata':metadata})
    payload={'scope_id':scope['scope_id'],'boundary_sha256':boundary,'assets':assets,'records':records,'source_manifests':[manifest_proof]}
    validate(payload,root);return payload,len(checked)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('product',choices=PRODUCTS);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    payload,nchecked=prepare(args.product);folder=BASE/PRODUCTS[args.product]
    target=folder/'dwh-context-payload.json';target.write_text(json.dumps(payload,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
    result={'status':'VERIFIED_READY','assets':len(payload['assets']),'records':len(payload['records']),'verified_files':nchecked}
    if args.apply:
        from sqlalchemy import text
        from backend.analytics.service import engine
        db=engine()
        try:
            with db.connect() as c:before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
            first=ingest(payload,db,apply=True);replay=ingest(payload,db,apply=True)
            with db.connect() as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
            if before!=after or replay['inserted_context']!=0:raise ValueError('Observation preservation or replay failed')
            result.update(status='APPLIED_VERIFIED',first_apply=first,repeat_apply=replay,
                          fact_observation_count_before=before,fact_observation_count_after=after,
                          payload_sha256=digest(target))
        finally:db.dispose()
    (folder/'dwh-context-ingestion.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))


if __name__=='__main__':main()
