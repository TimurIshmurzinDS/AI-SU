"""Read-only, source-preserving annual/quarterly reconciliation for the pilot.

Writes a derived evidence registry; does not update DWH facts or assert that
statistically corroborated units were explicitly declared by the workbook.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.export_assessment_evidence import atomic_json
from backend.analytics.service import engine
from sqlalchemy import text

ASSET = 'asset_7655c542232d4c689870715ede2acfce'
EXPECTED_SHA = '4ca29d8669b5997bd4165dbd3c1a18bf1ca1c0aa9cb58bd5e1e85765e7f4c95b'
CONFLICTS = {
    'ent_a136a31df21e54d1a19bbda5154db4cf':'ANNUAL_STATION_IDENTITY_CONFLICT',
    'ent_d60d38b9c1105adeac3dee3e08c949a1':'ANNUAL_STATION_IDENTITY_CONFLICT',
    'ent_c35ae9e4c6eb504b9d2cc0e2de2b63d3':'ANNUAL_SINGLE_PLANT_VS_REGISTRY_AGGREGATE',
}


def classify(quarters, annual):
    if {q['quarter'] for q in quarters}!={1,2,3,4} or len(quarters)!=4:
        return {'status':'UNRESOLVED_INCOMPLETE_YEAR','candidate_unit':None}
    if annual is None:
        return {'status':'UNRESOLVED_NO_ANNUAL_ANCHOR','candidate_unit':None}
    total=sum(Decimal(str(q['generation_value'])) for q in quarters)
    expected=Decimal(str(annual['generation_value']))
    # Published annual values are rounded to 0.001 million kWh.
    matches=[]
    for unit,factor in [('kWh',Decimal('0.000001')),('thousand_kWh',Decimal('0.001')),('million_kWh',Decimal('1'))]:
        residual=abs(total*factor-expected)
        if residual <= Decimal('0.000500001'):
            matches.append({'candidate_unit':unit,'factor_to_million_kwh':float(factor),
                'factor_to_mwh':float(factor*1000),'annual_residual_million_kwh':float(residual)})
    result={'quarter_raw_sum':float(total),'annual_million_kwh':float(expected)}
    if len(matches)==1:
        return {**result,**matches[0],'status':'CORROBORATED_ANNUAL_ROUNDING_NOT_SOURCE_DECLARED'}
    return {**result,'status':'UNRESOLVED_ANNUAL_MISMATCH' if not matches else 'UNRESOLVED_AMBIGUOUS_SCALE','candidate_unit':None}


def main():
    import openpyxl
    original=ROOT/'AI-For-Energy-parser/storage/bronze/objects/4c'/EXPECTED_SHA/'original.xlsx'
    if hashlib.sha256(original.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Source checksum mismatch')
    workbook=openpyxl.load_workbook(original,read_only=True,data_only=False)
    sheet=next(s for s in workbook if s.title.endswith('+'))
    headers={cell.column:cell.value for cell in next(sheet.iter_rows(min_row=1,max_row=1))}
    properties={'created':str(workbook.properties.created),'modified':str(workbook.properties.modified)}
    sheet_names=workbook.sheetnames
    source_rows={row[0].row:{'name':row[1].value,'capacity_mw':row[12].value,
                           'commissioning_year':row[11].value} for row in sheet.iter_rows(min_row=2) if row[0].row in (16,152,103)}
    workbook.close()
    eng=engine()
    try:
        with eng.connect() as c:
            quarterly=[dict(r) for r in c.execute(text('SELECT * FROM fact_hydropower_generation_quarterly ORDER BY station_entity_id,year,quarter,source_name')).mappings()]
            annual=[dict(r) for r in c.execute(text('SELECT * FROM fact_hydropower_generation_annual ORDER BY station_entity_id,year')).mappings()]
    finally: eng.dispose()
    annual_index={(r['station_entity_id'],r['year']):r for r in annual}
    groups=defaultdict(list)
    for q in quarterly: groups[(q['station_entity_id'],q['year'])].append(q)
    comparisons={}
    for key,values in groups.items():
        a=annual_index.get(key)
        if key[0] in CONFLICTS:
            result={'status':CONFLICTS[key[0]],'candidate_unit':None}
        else:
            result=classify(values,a)
        comparisons[key]={**result,'station_entity_id':key[0],'year':key[1],
            'quarter_count':len(values),'annual_source':({k:a.get(k) for k in ('source_name','source_asset_id','source_table_id','source_row','generation_value','generation_unit','metadata')} if a else None)}
    records=[]
    for q in quarterly:
        evidence=comparisons[(q['station_entity_id'],q['year'])]
        col=16+(q['year']-2023)*4+q['quarter']-1
        records.append({
            'record_key':{k:q[k] for k in ('station_entity_id','year','quarter','source_name')},
            'source_asset_id':ASSET,'source_sha256':EXPECTED_SHA,'source_sheet':q['source_sheet'],
            'source_row':q['source_row'],'source_column':q['source_column'],
            'workbook_header':headers.get(col),'raw_value':q['generation_value_raw'],
            'numeric_value':q['generation_value'],'source_declared_unit':q['generation_unit'],
            'source_unit_status':q['unit_status'],'derived_unit_status':evidence['status'],
            'candidate_unit':evidence.get('candidate_unit'),
            'candidate_mwh':q['generation_value']*evidence['factor_to_mwh'] if evidence.get('factor_to_mwh') else None,
            'physical_conversion_confirmed_by_quarterly_source':False,
            'annual_reconciliation_key':f"{q['station_entity_id']}:{q['year']}",
        })
    payload={'schema_version':'quarterly-generation-unit-evidence-v1',
        'generated_at':datetime.now(timezone.utc).isoformat(),'scope':'ILI_BALKHASH_PILOT',
        'original_preserved':True,'dwh_modified':False,
        'source':{'asset_id':ASSET,'sha256':EXPECTED_SHA,'origin':'manual','source_url':None,
                  'sheets':sheet_names,'properties':properties,'quarterly_unit_headers':'unspecified'},
        'counts':dict(Counter(r['derived_unit_status'] for r in records)),
        'source_declared_quarterly_units_confirmed':sum(r['source_declared_unit'] is not None for r in records),
        'records':records,'annual_comparisons':list(comparisons.values()),
        'identity_conflict_evidence':{
            'registry_rows':source_rows,
            'baskan_1_owner_url':'https://energomost.kz/upperbaskan1/',
            'baskan_1_owner_claim':{'commissioned':2015,'capacity_mw':4.2},
            'correct_annual_mapping':[
                {'kegoc_source_row':45,'source_name':'Verkh-Baskanskaya-1','current_entity_id':'ent_a136a31df21e54d1a19bbda5154db4cf','proposed_entity_id':'ent_d60d38b9c1105adeac3dee3e08c949a1','registry_row':16},
                {'kegoc_source_row':46,'source_name':'Verkhne Baskanskaya-2,3','current_entity_id':'ent_d60d38b9c1105adeac3dee3e08c949a1','proposed_entity_id':'ent_a136a31df21e54d1a19bbda5154db4cf','registry_row':152}],
            'karatal_annual_row51_scope':'HPP-1 only; registry row103 is a differently sized aggregate; no automatic remap'},
        'limitations':['Annual rounding agreement corroborates a unit hypothesis but is not an explicit quarterly source declaration.',
            'No unit propagation across unmatched years or station identities.',
            'No original values, unit declarations or canonical mappings overwritten.',
            'Cross-source discrepancies may represent gross/net measurement, scope, identity or transcription differences; no averaging.',
            'Exact original public URL and published quarterly release not found; workbook is a manual import.']}
    out=ROOT/'output/assessment-evidence/quarterly-unit-evidence.json'
    artifact=atomic_json(out,payload)
    # Compact publication used by the dossier. It carries reviewed source
    # fingerprints, never replaces original observations or canonical IDs.
    compact_quarterly=[]
    for row in records:
        key=row['record_key']
        compact_quarterly.append({
            'evidence_id':f"fact_hydropower_generation_quarterly:{key['station_entity_id']}:{key['year']}:{key['quarter']}:{key['source_name']}",
            'expected_value':row['numeric_value'],'source_row':row['source_row'],'source_sheet':row['source_sheet'],
            'status':row['derived_unit_status'],'candidate_unit':row['candidate_unit'],
            'candidate_mwh':row['candidate_mwh'],'source_asset_id_reference':ASSET,
            'source_sha256':EXPECTED_SHA,'annual_reconciliation_key':row['annual_reconciliation_key'],
            'physical_conversion_confirmed_by_quarterly_source':False,
        })
    conflicts=[]
    mapping={item['current_entity_id']:item for item in payload['identity_conflict_evidence']['correct_annual_mapping']}
    for row in annual:
        identity=row['station_entity_id']
        if identity not in CONFLICTS:
            continue
        conflicts.append({
            'evidence_id':f"fact_hydropower_generation_annual:{identity}:{row['year']}:{row['source_name']}",
            'expected_value':row['generation_value'],'source_row':row['source_row'],
            'source_asset_id':row['source_asset_id'],'source_table_id':row['source_table_id'],
            'source_raw_name':row['metadata'].get('raw_name'),
            'status':'ENTITY_ATTRIBUTION_CONFLICT' if identity in mapping else 'ENTITY_SCOPE_CONFLICT',
            'proposed_entity_id':mapping.get(identity,{}).get('proposed_entity_id'),
            'supporting_urls':['https://energomost.kz/upperbaskan1/'] if identity in mapping else [],
            'review_basis':CONFLICTS[identity],'automatic_reassignment_allowed':False,
        })
    crosswalk_path=ROOT/'output/assessment-evidence/entity-crosswalk-audit.json'
    crosswalk=json.loads(crosswalk_path.read_text(encoding='utf-8')).get('confirmed_crosswalk',[]) if crosswalk_path.exists() else []
    safe_crosswalk=[]
    for row in crosswalk:
        safe_crosswalk.append({k:v for k,v in row.items() if k!='evidence'} | {
            'evidence':{k:v for k,v in row['evidence'].items() if k!='original_workbook_path'}})
    compact={
        'schema_version':'quarterly-unit-interpretation-v1','generated_at':payload['generated_at'],
        'source_registry_sha256':artifact['sha256'],'source':payload['source'],
        'quarterly_records':compact_quarterly,'annual_attribution_conflicts':conflicts,
        'source_record_crosswalk':safe_crosswalk,'limitations':payload['limitations'],
    }
    atomic_json(ROOT/'data/assessment_context/quarterly-unit-evidence.json',compact)
    summary={k:payload[k] for k in ('schema_version','generated_at','scope','counts','source_declared_quarterly_units_confirmed','source','identity_conflict_evidence','limitations')}
    summary['artifact']=artifact
    atomic_json(ROOT/'docs/reports/2026-11-04-quarterly-unit-evidence.json',summary)
    print(json.dumps({'records':len(records),'counts':payload['counts'],'artifact':artifact},indent=2))


if __name__=='__main__':main()
