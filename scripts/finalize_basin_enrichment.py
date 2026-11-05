"""Verify completed basin jobs, import evidence and save local/Hugging Face metadata."""
from pathlib import Path
import hashlib
import json
import sys
from sqlalchemy import text,bindparam

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.analytics.service import engine
from backend.analytics.basin_linkage import basin_linkage
from backend.analytics.basin_water_satellite_pairs import water_satellite_pairs
from scripts.ingest_basin_satellite_archive import ingest_archive
from scripts.run_basin_satellite_plan import prepare_jobs
from backend.eo import archive_jobs


def main():
    inputs=[ROOT/'data/assessment_context'/name for name in (
        'ili_balkhash_satellite_plan.json','ili_balkhash_satellite_overlap_plan.json')]
    paths=[p for source in inputs for p in prepare_jobs(json.loads(source.read_bytes()),
        ROOT/'AI-For-Energy-parser/storage/eo/full_extent')]
    # Mask and publication verification precede any DWH transaction.
    for path in paths:archive_jobs.load_published_result(path,verify_masks=True)
    db=engine()
    try:
        dry=ingest_archive(paths,db)
        applied=ingest_archive(paths,db,apply=True)
        repeated=ingest_archive(paths,db,apply=True)
        assert repeated['inserted']==0
        with db.connect() as c:
            rows=[dict(row) for row in c.execute(text('''SELECT job_id,month,reference_feature_id,
                canonical_entity_id,metadata_json FROM reviewed_basin_satellite_month
                WHERE job_id IN :ids ORDER BY job_id,month LIMIT :limit''').bindparams(bindparam('ids',expanding=True)),
                {'ids':[p.name for p in paths],'limit':len(paths)+1}).mappings()]
        assert len(rows)==len(paths)
        jobs=[];selected=set();catalogue=0
        for row in rows:
            meta=json.loads(row.pop('metadata_json'))
            selected.update(s['scene_id'] for s in meta['selected_sources'])
            catalogue+=meta['catalogue_scene_count']
            jobs.append({**row,**meta})
        manifest={'schema_version':'reviewed-basin-satellite-manifest/v1','jobs':jobs,
            'input_plan_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
            'limitations':['COMPUTED_UNVALIDATED','MONTHLY_COMPOSITE_NOT_SINGLE_DATE',
                'REFERENCE_ONLY_WHEN_CANONICAL_ENTITY_ID_NULL','WATER_AREA_NOT_STORAGE_DISCHARGE_OR_POWER']}
        target=ROOT/'data/assessment_context/ili_balkhash_basin_satellite_manifest.json'
        target.write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        pairs=water_satellite_pairs('ent_0c28ddba5e0b5fc3b0947e281f7cb37f',engine=db)
        assert {'2023-06','2023-09'}.issubset({p['month'] for p in pairs['pairs']})
        linkage=basin_linkage(engine=db)
        summary={'status':'VERIFIED','dry_run':dry,'applied':applied,'repeat_import':repeated,
            'new_satellite_months':len(jobs),'canonical_months':sum(j['canonical_entity_id'] is not None for j in jobs),
            'reference_only_months':sum(j['canonical_entity_id'] is None for j in jobs),
            'selected_distinct_scenes':len(selected),'catalogue_scene_month_associations':catalogue,
            'topology_edges':linkage['total_edges'],'pair_count':len(pairs['pairs']),
            'water_satellite_pairs':pairs,'monthly':[{k:j.get(k) for k in ('job_id','month','reference_feature_id',
                'canonical_entity_id','scientific_validation','result_sha256')}|{'metrics':{k:j['published_month'].get(k)
                    for k in ('water_area_km2','water_area_lower_km2','water_area_upper_km2','valid_pixel_fraction','quality_flags')}} for j in jobs],
            'manifest_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
            'publication':'LOCAL_VERIFIED_HUGGING_FACE_AUTH_PENDING'}
        report=ROOT/'docs/reports/2026-11-05-basin-enrichment-acceptance.json'
        report.write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        print(json.dumps({k:v for k,v in summary.items() if k not in ('water_satellite_pairs','monthly')},ensure_ascii=False))
    finally:db.dispose()


if __name__=='__main__':main()
