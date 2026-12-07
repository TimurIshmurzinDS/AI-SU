"""Add source-coordinate memberships for newly imported meteorological stations."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_kazhydromet_climate import verified_input,entity_id,digest
from scripts.ingest_balkhash_alakol_scope import immutable_rows
from scripts.ingest_modis_scope_context import immutable_json
from sqlalchemy import Table,MetaData,select


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--scope-manifest',type=Path,required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    manifest,stations,documents,specs,rows=verified_input(a.manifest,a.scope_manifest);scope=manifest['scope_id'];sha=manifest['boundary_sha256']
    folder=a.manifest.parent.resolve();cp=folder/'basin-meteo-stations.geojson';ip=folder/'dwh-station-identity-registry.json'
    proof=lambda p:{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)}
    members=[]
    for code,f in stations.items():
        props=f['properties'];members.append({'entity_id':entity_id(code),'membership_basis':'EXACT_PROVIDER_CODE_AND_COORDINATE_IN_KAZAKHSTAN_MANAGEMENT_BASIN',
            'evidence':{'station_id':code,'coordinates':f['geometry']['coordinates'],'source':proof(cp),'identity_registry':proof(ip),'boundary_sha256':sha},
            'metadata':{'canonical_name':props['archive_name'],'entity_type':'meteorological_station','country_code':'KZ','reference_layer_only':False}})
    payload={'scope_id':scope,'boundary_sha256':sha,'sources':[proof(cp),proof(ip),proof(a.manifest.resolve()),proof(a.scope_manifest.resolve())],
        'members':members,'references':[],'edges':[],'identity_conflicts':[],'unresolved_zero_observation_station_identities':[]}
    immutable_json(folder/'scope-membership-payload.json',payload)
    result={'status':'PREPARED','members':len(members)}
    if a.apply:
        from backend.analytics.service import engine
        db=engine();expected=[{**m,'scope_id':scope,'boundary_sha256':sha} for m in members]
        try:
            with db.begin() as c:
                md=MetaData();t=Table('bridge_basin_scope_entity',md,autoload_with=c);entities=Table('dim_entity',md,autoload_with=c)
                found={r['entity_id']:r for r in c.execute(select(entities).where(entities.c.entity_id.in_([m['entity_id'] for m in members]))).mappings()}
                for code,f in stations.items():
                    row=found[entity_id(code)]
                    if row['entity_type']!='meteorological_station' or row['canonical_name']!=f['properties']['archive_name'] or row['metadata']['coordinates']!=f['geometry']['coordinates']:raise ValueError('DWH station identity/coordinates mismatch')
                inserted=immutable_rows(c,t,expected,scope,['entity_id'],allow_additional_existing=True)
                replay=immutable_rows(c,t,expected,scope,['entity_id'],allow_additional_existing=True)
                if replay:raise ValueError('Membership replay inserted')
            with db.connect() as c:
                actual={r['entity_id']:dict(r) for r in c.execute(select(t).where(t.c.scope_id==scope,t.c.entity_id.in_([m['entity_id'] for m in members]))).mappings()}
                if any(actual.get(r['entity_id'])!=r for r in expected):raise ValueError('Membership exact readback mismatch')
            result={'status':'APPLIED_VERIFIED','inserted_members':inserted,'replay_inserted':replay,'exact_members_verified':len(expected),'payload_sha256':digest(folder/'scope-membership-payload.json')}
        finally:db.dispose()
    immutable_json(folder/('scope-membership-ingestion.json' if a.apply else 'scope-membership-validation.json'),result);print(json.dumps(result))


if __name__=='__main__':main()
