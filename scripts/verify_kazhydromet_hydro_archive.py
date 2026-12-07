"""Read-only exact archive-to-DWH verification; never invokes the ingestion writer."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from sqlalchemy import MetaData,Table,select,text

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.ingest_kazhydromet_hydro_archive import (
    DEFAULT,SOURCE,URL,UNITS,document_id,digest,verified_input,observation_payload,
)


def verified_inputs(manifest_path,historical_registry=None):
    return verified_input(manifest_path,historical_registry)


def verify_database(connection,documents,rows,boundary_sha,batch_size=1000,*,set_read_only=True,reviewed_scope=None):
    if batch_size<1:raise ValueError('Positive batch size required')
    if set_read_only and connection.dialect.name=='postgresql':connection.execute(text('SET TRANSACTION READ ONLY'))
    md=MetaData()
    tables={name:Table(name,md,autoload_with=connection) for name in (
        'dim_document','dim_parameter','fact_observation','fact_provenance')}
    parameters={}
    for name,unit in UNITS.items():
        table=tables['dim_parameter']
        p=connection.execute(select(table).where(table.c.domain=='hydrology',table.c.parameter_name==name)).mappings().one()
        if p['canonical_unit']!=unit:raise ValueError('Parameter unit differs')
        parameters[name]=p['parameter_id']
    docs={d['station_code']:d for d in documents}
    if len(docs)!=len(documents):raise ValueError('Duplicate station documents')
    table=tables['dim_document']
    for d in documents:
        expected={'asset_id':document_id(d['sha256']),'source_id':SOURCE,'original_filename':Path(d['path']).name,
            'source_url':d['source_url'],'detected_format':'json','detected_mime_type':'application/json',
            'sha256':d['sha256'],'bronze_path':d['path'],'metadata':{'station_code':d['station_code'],
                'protocol':'Shiny WebSocket request and raw response frames','content_addressed':True}}
        actual=connection.execute(select(table).where(table.c.asset_id==expected['asset_id'])).mappings().one_or_none()
        if actual is None or any(actual[k]!=v for k,v in expected.items()):raise ValueError('Document readback differs')
    result={'verified_documents':len(docs),'verified_observations':0,'verified_provenance':0,'source_null_rows':0,'skipped_unreviewed_rows':0,'read_only':set_read_only}
    selected_assets=[document_id(d['sha256']) for d in documents]
    batch=[];seen=set()
    def flush():
        if not batch:return
        fact=tables['fact_observation'];prov=tables['fact_provenance']
        ids=[p['canonical_fact_id'] for p,_ in batch]
        actual={r['canonical_fact_id']:r for r in connection.execute(select(fact).where(fact.c.canonical_fact_id.in_(ids))).mappings()}
        # Later immutable source snapshots may legitimately corroborate these facts.
        # Verify every expected proof in this publication without rejecting other documents.
        proofs={(r['canonical_fact_id'],r['asset_id'],r['evidence_id']):r for r in connection.execute(select(prov).where(prov.c.canonical_fact_id.in_(ids),prov.c.source_id==SOURCE,prov.c.asset_id.in_(selected_assets))).mappings()}
        if len(actual)!=len(batch) or len(proofs)!=len(batch):raise ValueError('Missing or extra archive facts/provenance')
        for payload,proof in batch:
            a=actual[payload['canonical_fact_id']]
            if any(a[k]!=v for k,v in payload.items()) or a.get('value_text') is not None or a.get('value_json') is not None:raise ValueError('Observation readback differs')
            p=proofs.get((proof['canonical_fact_id'],proof['asset_id'],proof['evidence_id']))
            if p is None or any(p[k]!=v for k,v in proof.items()):raise ValueError('Provenance readback differs')
        result['verified_observations']+=len(batch);result['verified_provenance']+=len(batch);batch.clear()
    for row in rows:
        payload=observation_payload(row,parameters,boundary_sha,reviewed_scope=reviewed_scope)
        if payload is None:result['skipped_unreviewed_rows']+=1;continue
        identifier=payload['canonical_fact_id']
        if identifier in seen:raise ValueError('Duplicate source identity')
        seen.add(identifier)
        d=docs.get(row['station_code'])
        if not d or row['raw_response_sha256']!=d['sha256']:raise ValueError('Source station document mismatch')
        proof={'canonical_fact_id':identifier,'asset_id':document_id(d['sha256']),'source_id':SOURCE,
            'evidence_id':f"shiny:{row['station_code']}:{row['parameter']}:{row['date']}",
            'validation_score':None,'metadata':{'source_url':URL,'source_sha256':d['sha256'],'raw_response_path':d['path'],
                'locator':{'station_code':row['station_code'],'table':'table_1' if row['parameter']=='water_level' else 'table_2','date':row['date']},
                'validation':'SOURCE_PUBLISHED_NOT_INDEPENDENTLY_VALIDATED'}}
        result['source_null_rows']+=payload['value_numeric'] is None
        batch.append((payload,proof))
        if len(batch)>=batch_size:flush()
    flush()
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,default=DEFAULT)
    parser.add_argument('--output',type=Path,default=DEFAULT.parent/'dwh-readback.json')
    parser.add_argument('--historical-registry',type=Path)
    args=parser.parse_args()
    manifest,documents,rows=verified_inputs(args.manifest,args.historical_registry)
    # Verify the actual boundary file as well as the publication-to-manifest binding.
    if digest(ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson')!=manifest['boundary_sha256']:raise ValueError('Boundary file changed')
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:result=verify_database(c,documents,rows(),manifest['boundary_sha256'])
    finally:db.dispose()
    expected=sum(manifest['connected_observation_counts'].values())
    nonnull=sum(manifest['connected_nonnull_observation_counts'].values())
    if result['verified_observations']!=expected or result['source_null_rows']!=expected-nonnull:raise ValueError('Manifest counts differ')
    result.update(status='PERSISTED_VERIFIED',applied=False,source_manifest_sha256=digest(args.manifest),
        boundary_sha256=manifest['boundary_sha256'],coverage='ALL_REVIEWED_ROWS_IN_SELECTED_MANIFEST')
    if args.historical_registry:result['historical_registry']={'path':args.historical_registry.as_posix(),'sha256':digest(args.historical_registry),'original_manifest_preserved':True}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.output.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');temporary.replace(args.output)
    print(json.dumps(result))


if __name__=='__main__':main()
