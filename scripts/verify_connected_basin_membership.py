"""Read-only full-basin membership, immutable legacy and API service verification."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from sqlalchemy import text
from scripts.ingest_connected_basin_membership import OUT,read,digest,SCOPE,snapshot

def main():
    from backend.analytics.service import engine
    from backend.analytics.basin_coverage import full_basin_hpp_inventory
    p=read(OUT/'membership-payload.json');receipt=read(OUT/'ingestion.json');db=engine()
    try:
        with db.connect() as c:
            rows=[dict(r) for r in c.execute(text('select * from bridge_basin_scope_entity where scope_id=:s order by entity_id'),{'s':SCOPE}).mappings()]
            expected=[{**m,'scope_id':SCOPE,'boundary_sha256':p['boundary_sha256']} for m in p['members']]
            if rows!=expected:raise ValueError('Exact membership readback differs')
            if snapshot(c)!=receipt['before']:raise ValueError('Legacy scope/entity/fact snapshot changed')
            cn=read(ROOT/'output/basin-coverage/continuation-20261118/china-hydropower/canonical-entities.json')
            ids={r['entity_id'] for r in rows}
            if not all(m['row']['entity_id'] in ids for m in cn):raise ValueError('Chinese member missing')
            if sum(m['metadata'].get('entity_type')=='meteorological_station' for m in rows)!=38:raise ValueError('Station membership incomplete')
            count=c.execute(text('select count(*),count(distinct canonical_fact_id) from vw_connected_basin_observations')).one()
            if count[0]!=count[1]:raise ValueError('View duplicates facts')
        for proof in p['sources']:
            if digest(ROOT/proof['path'])!=proof['sha256']:raise ValueError('Source proof changed')
        api=full_basin_hpp_inventory(db);apiids={m['entity_id'] for m in api['entities']}
        if not all(m['row']['entity_id'] in apiids for m in cn):raise ValueError('Full inventory omits Chinese member')
        if api['membership_storage_origin']!='DWH_REVIEWED_MEMBERSHIP':raise ValueError('Unexpected archive fallback')
        r={'status':'VERIFIED','exact_membership_rows':len(rows),'source_proofs_verified':len(p['sources']),
            'china_hpp_ids_present':len(cn),'meteo_station_ids_present':38,'view_observations':count[0],
            'distinct_canonical_fact_ids':count[1],'full_inventory_hpp_count':len(apiids),
            'membership_storage_origin':api['membership_storage_origin'],'api_status':api['status'],
            'planned_project_records':api['counts']['planned_project_records'],
            'legacy_snapshot_unchanged':True,'payload_sha256':digest(OUT/'membership-payload.json')}
        (OUT/'independent-readback.json').write_text(json.dumps(r,indent=2),encoding='utf8');print(json.dumps(r))
    finally:db.dispose()

if __name__=='__main__':main()
