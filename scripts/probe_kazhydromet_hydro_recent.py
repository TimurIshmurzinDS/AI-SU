"""Public recent-period checks for every official administrative post, no DWH writes."""
import asyncio,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'AI-For-Energy-parser')]
from src.orchestration import kazhydromet_hydro_refresh as refresh
from src.orchestration.full_run import RunLock
from scripts.ingest_balkhash_alakol_scope import read,digest,proof

def run():
    manifest=read(ROOT/refresh.BASELINE/'manifest.json')
    artifact=next(a for a in manifest['artifacts'] if a['role']=='all_station_outcome_ledger')
    p=ROOT/artifact['path']
    if digest(p)!=artifact['sha256']:raise ValueError('Official station registry changed')
    stations=read(p)
    if len(stations)!=100 or len({s['station_code'] for s in stations})!=100:raise ValueError('Expected all100official posts')
    summaries=[]
    with RunLock(ROOT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        for start,end,label in [('2025-01-01','2025-12-31','2025'),('2026-01-01','2026-11-17','2026-to-Nov17')]:
            period=refresh.validate_period(start,end)
            folder=ROOT/refresh.NAMESPACE/('kz-all100-latest-'+label)
            plan={'requested_period':list(period),'stations':stations,'station_registry_proof':artifact,'purpose':'ALL100_PROVIDER_POST_RECENT_WINDOW_VERIFICATION_NOT_DWH_IMPORT','unmatched_identity_policy':'QUARANTINE_ANY_NONEMPTY_SOURCE_RESPONSE'}
            refresh.write_plan(folder,plan)
            asyncio.run(refresh.acquire(folder,plan))
            outcomes=[]
            for s in stations:
                raw=folder/'raw'/(s['station_code']+'.json');rows=refresh.validate_response(read(raw),s['station_code'],period)
                dates=[r['date'] for r in rows]
                outcomes.append({'station_code':s['station_code'],'canonical_entity_id':s.get('canonical_entity_id'),'observations':len(rows),'numeric_observations':sum(r['value'] not in ('',None) for r in rows),'actual_period':[min(dates),max(dates)] if dates else [],'source':proof(raw),'quarantined_for_identity_review':bool(rows and not s.get('canonical_entity_id'))})
            summary={'status':'ALL100_PUBLIC_RESPONSES_VERIFIED','requested_period':list(period),'stations':100,'observations':sum(s['observations'] for s in outcomes),'station_outcomes':outcomes,'no_DWH_writes':True,'limitation':'No records in this public app response is not proof that the provider has no unpublished operational records.'}
            refresh.immutable_json(folder/'recent-period-verification.json',summary);summaries.append(summary)
            print(json.dumps({'period':period,'stations':100,'observations':summary['observations'],'receipt':str(folder/'recent-period-verification.json')}),flush=True)
    return summaries

if __name__=='__main__':run()
