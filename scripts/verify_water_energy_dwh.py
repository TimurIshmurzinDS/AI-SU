"""Read back every imported context row and compare it to the checked payload."""
from pathlib import Path
import json
import sys
import argparse
from sqlalchemy import text,bindparam
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.analytics.service import engine
from scripts.ingest_basin_geoai_context import digest


def observation_receipt_context(receipt,current):
    before=receipt.get('fact_observation_count_before')
    after=receipt.get('fact_observation_count_after')
    if before is not None and after is not None and before!=after:
        raise ValueError('Original context ingestion changed observation count')
    return {'historical_ingestion_observation_count':after if after is not None else before,
            'current_observation_count':current,
            'semantics':'Context readback verifies its own rows; later instrument imports require separate observation receipts.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=ROOT/'output/basin-coverage/geoai-20261117/water-energy')
    folder=parser.parse_args().folder.resolve()
    if not folder.is_relative_to(ROOT):raise ValueError('Verification folder outside project')
    payload=json.loads((folder/'dwh-context-payload.json').read_text(encoding='utf-8'))
    receipt=json.loads((folder/'dwh-context-ingestion.json').read_text(encoding='utf-8'))
    if receipt['payload_sha256']!=digest(folder/'dwh-context-payload.json'):raise ValueError('Stale receipt')
    asset_ids=[a['asset_id'] for a in payload['assets']]
    db=engine()
    try:
        with db.connect() as connection:
            if connection.dialect.name=='postgresql':connection.execute(text('SET TRANSACTION READ ONLY'))
            statement=text('SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND asset_id IN :assets').bindparams(bindparam('assets',expanding=True))
            rows=connection.execute(statement,{'scope':payload['scope_id'],'assets':asset_ids}).mappings().all()
            facts=connection.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
            total=connection.execute(text('SELECT count(*) FROM fact_basin_geoai_context WHERE scope_id=:scope'),{'scope':payload['scope_id']}).scalar_one()
            statement=text('SELECT asset_id,sha256,source_url FROM dim_document WHERE asset_id IN :assets').bindparams(bindparam('assets',expanding=True))
            documents={r['asset_id']:dict(r) for r in connection.execute(statement,{'assets':asset_ids}).mappings()}
        actual={(r['reference_feature_id'],r['asset_id'],r['metric']):dict(r) for r in rows}
        if len(actual)!=len(payload['records']):raise ValueError('Context count mismatch')
        for expected in payload['records']:
            row=actual[(expected['reference_feature_id'],expected['asset_id'],expected['metric'])]
            if isinstance(row['metadata'],str):row['metadata']=json.loads(row['metadata'])
            if row['boundary_sha256']!=payload['boundary_sha256']:raise ValueError('Boundary mismatch')
            if any(row[key]!=value for key,value in expected.items()):raise ValueError('Context value or metadata mismatch')
        for asset in payload['assets']:
            if any(documents[asset['asset_id']][key]!=asset[key] for key in ('sha256','source_url')):raise ValueError('Document provenance mismatch')
        observation_context=observation_receipt_context(receipt,facts)
        result={'status':'VERIFIED','context_rows_exactly_compared':len(rows),'documents_verified':len(documents),
                'scope_context_rows_total':total,'fact_observation_count':facts,'observation_context':observation_context,
                'source_payload_sha256':digest(folder/'dwh-context-payload.json')}
        (folder/'dwh-readback-verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result))
    finally:db.dispose()


if __name__=='__main__':main()
