"""Stream native decadal/monthly source statistics; no daily substitutions or DWH writes."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
sys.path.insert(0,str(ROOT))
from scripts.climate_decadal_validation import validate_source,calendar_period
from src.facts.adapters.kazhydromet_annual_daily import parse_cell
VERSION='dm-climat-native-decadal-v1'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def headers(html):
    rows=BeautifulSoup(html,'html.parser').find_all('tr');grid=[{}for _ in rows]
    for y,row in enumerate(rows):
        x=0
        for cell in row.find_all('th',recursive=False):
            while x in grid[y]:x+=1
            name=cell.get_text(' ',strip=True);w=int(cell.get('colspan',1));h=int(cell.get('rowspan',1))
            for yy in range(y,y+h):
                for xx in range(x,x+w):
                    if yy>=len(grid)or xx in grid[yy]:raise ValueError('Header span overlap')
                    grid[yy][xx]=name
            x+=w
    if not grid or any(set(g)!=set(grid[0])for g in grid):raise ValueError('Header grid mismatch')
    return [list(dict.fromkeys(g[x]for g in grid))for x in sorted(grid[0])]
def source_unit(label):
    for unit in ['м/с','гПа','проц.','мм','см','град.']:
        if unit in label:return unit
    return None
def typed_cell(raw,label):
    categorical='шифр' in label or 'ст. покр' in label
    if categorical:
        parsed=parse_cell(str(raw));missing=parsed['status']in ['BLANK_CELL','SOURCE_MISSING_OR_REJECTED']
        return {'raw':raw,'value':None,'category_code':None if missing else str(raw).strip(),'status':parsed['status']if missing else'SOURCE_CATEGORY_CODE'}
    cell=parse_cell(str(raw));cell['category_code']=None
    value=cell['value'];unit=source_unit(label)
    if value is not None:
        invalid=(unit=='проц.'and not 0<=value<=100)or(unit in ['м/с','гПа','мм','см']and value<0)
        if invalid:cell['status']='REVIEW_PHYSICAL_RANGE_SOURCE_VALUE_RETAINED'
    return cell
def run(source,output,supplement=None,snapshot_date='2026-11-18'):
    source=Path(source);output=Path(output);plan=read(source/'request-plan.json');output.mkdir(parents=True,exist_ok=False)
    for proof in plan['source_proofs']:
        if sha(proof['path'])!=proof['sha256']:raise ValueError('Reviewed source/identity proof changed')
    supplemental=None
    if supplement:
        supplemental=read(Path(supplement)/'request-plan.json')
        if supplemental['stations']!=plan['stations']or supplemental['source_proofs']!=plan['source_proofs']:raise ValueError('Supplement identity/proof differs')
    byname=collections.defaultdict(list)
    for s in plan['stations']:byname[s['decadal_source_name']].append(s)
    counts=collections.Counter();seen=set();inventory=[];proofs=[];parameter_headers={}
    with gzip.open(output/'typed-source-candidates.jsonl.gz','wt',encoding='utf-8')as sink:
        for request in plan['requests']:
            f=source/'raw'/f"{request['id']}.json";pf=Path(str(f)+'.proof.json')
            active_plan=source/'request-plan.json'
            if not pf.exists()and supplemental:
                matching=[r for r in supplemental['requests']if r['id']==request['id']]
                if matching:
                    if matching!=[request]:raise ValueError('Supplement request differs')
                    f=Path(supplement)/'raw'/f"{request['id']}.json";pf=Path(str(f)+'.proof.json');active_plan=Path(supplement)/'request-plan.json'
            if not pf.exists():inventory.append({'request_id':request['id'],'status':'MISSING_OR_FAILED_ACQUISITION'});continue
            p=read(pf)
            if sha(f)!=p['sha256']or p['plan_sha256']!=sha(active_plan):raise ValueError('Source proof mismatch')
            if active_plan!=source/'request-plan.json':proofs.append({'path':str(active_plan),'sha256':sha(active_plan)})
            proofs.extend([{'path':str(f),'sha256':sha(f)},{'path':str(pf),'sha256':sha(pf)}]);data=read(f)
            if not p.get('fresh_draw_verified'):inventory.append({'request_id':request['id'],'status':p['status']});continue
            validate_source(data,p,request)
            hs=headers(data['header_html']);parameter_headers[request['table']]={'column_headers':hs,'source_table_label':data['source_tab_label']}
            rowgroups=collections.defaultdict(list)
            for row in data['rows']:rowgroups[(row[0],row[1],row[2],str(row[3]).strip())].append(row)
            actualnames=set();actualmonths=set();numericmonths=collections.defaultdict(set)
            for rowindex,row in enumerate(data['rows'],1):
                if len(row)!=len(hs):raise ValueError('Row/header count differs')
                name,year,month,slot=row[:4];slot=slot.strip();year=int(year);month=int(month)
                if name not in request['inputs']['stn_dc']or str(year)not in request['inputs']['syear_dc']or str(month)not in request['inputs']['smonth_dc']:raise ValueError('Source row outside request')
                if slot not in ['1д','2д','3д','Мес']:raise ValueError('Unknown native temporal slot')
                actualnames.add(name);actualmonths.add(month);stations=byname[name]
                duplicates=rowgroups[(name,year,month,slot)];ambiguous_rows=len(duplicates)>1
                mapped=len(stations)==1 and not ambiguous_rows
                canonical=stations[0]['reviewed_canonical_identity']['canonical_entity_id']if mapped else None
                for col,raw in enumerate(row[4:],4):
                    label=' / '.join(hs[col]);cell=typed_cell(raw,label)
                    if cell['value']is not None:numericmonths[name].add(month)
                    key=(request['table'],name,year,month,slot,col,rowindex)
                    if key in seen:raise ValueError('Duplicate native source key')
                    seen.add(key);counts[cell['status']]+=1;counts['MAPPED_IDENTITY'if mapped else'IDENTITY_QUARANTINE']+=1
                    duplicate_status='NONE'
                    if ambiguous_rows:
                        duplicate_status='IDENTICAL_SOURCE_DUPLICATES'if len({str(r[col])for r in duplicates})==1 else'CONFLICTING_SOURCE_DUPLICATES'
                        counts[duplicate_status]+=1
                    record={'candidate_id':hashlib.sha256(json.dumps(key,ensure_ascii=False).encode()).hexdigest(),'source_station_name':name,'provider_station_codes':[s['station_id']for s in stations],'canonical_entity_id':canonical,'identity_status':'EXACT_REVIEWED_NAME'if mapped else'HOMONYM_QUARANTINE','source_year':year,'source_month':month,'source_slot':slot,'temporal_grain':'SOURCE_MONTHLY_STATISTIC'if slot=='Мес'else'SOURCE_DECADAL_STATISTIC','source_statistic_table':data['source_tab_label'],'parameter_source_header':hs[col],'source_unit':source_unit(label),'source_sha256':p['sha256'],'source_path':str(f),'source_row':rowindex,'source_column':col,'scope_id':plan['scope_id'],'boundary_sha256':plan['boundary_sha256'],'dwh_eligible':False,**cell}
                    record['duplicate_status']=duplicate_status
                    record.update(calendar_period(year,month,slot,snapshot_date))
                    future_numeric=record['snapshot_period_status']=='FUTURE_SOURCE_PERIOD'and cell['value']is not None
                    record['source_quality_flags']=['FUTURE_PERIOD_NUMERIC_QUARANTINE']if future_numeric else[]
                    record['source_value_review_required']=future_numeric or not mapped or cell['status'].startswith('REVIEW_')
                    counts['period:'+record['snapshot_period_status']]+=1
                    if future_numeric:counts['FUTURE_PERIOD_NUMERIC_QUARANTINE']+=1
                    sink.write(json.dumps(record,ensure_ascii=False)+'\n')
            inventory.append({'request_id':request['id'],'status':'TYPED_SOURCE_STAGING','rows':len(data['rows']),'actual_source_names':sorted(actualnames),'requested_names_without_rows':sorted(set(request['inputs']['stn_dc'])-actualnames),'structural_source_months_not_availability':sorted(actualmonths),'months_with_numeric_source_cells_by_name':{k:sorted(v)for k,v in numericmonths.items()}})
    for name,value in [('source-inventory.json',inventory),('parameter-source-headers.json',parameter_headers)]:
        (output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    manifest={'status':'REVIEW_GATED_SOURCE_STAGING_NO_DWH_WRITES','version':VERSION,'snapshot_date':snapshot_date,'code_proofs':[{'path':str(p),'sha256':sha(p)}for p in [Path(__file__),ROOT/'scripts/climate_decadal_validation.py',ROOT/'AI-For-Energy-parser/src/facts/adapters/kazhydromet_annual_daily.py']],'source_plan':{'path':str(source/'request-plan.json'),'sha256':sha(source/'request-plan.json')},'source_proofs':proofs,'counts':dict(counts),'unique_source_cells':len(seen),'requested_tables':len(plan['requests']),'typed_tables':sum(x['status']=='TYPED_SOURCE_STAGING'for x in inventory),'script_sha256':sha(__file__),'artifacts':[{'path':str(p),'sha256':sha(p)}for p in output.iterdir()],'limitations':['Source table statistic and source decade/month slot retained separately; no daily reconstruction or recomputed means.','Native precipitation column says daily amount; aggregation interpretation retained as source-native, not assumed decade sum.','Source degrees header is retained as град.; no unsupported Celsius unit assignment.','2026 partial availability assessed per native rows, not assumed full year.','Homonymous station names remain canonical NULL.']}
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8');return manifest
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',required=True);p.add_argument('--supplement-source');p.add_argument('--snapshot-date',default='2026-11-18');a=p.parse_args();m=run(a.source,a.output,a.supplement_source,a.snapshot_date);print(json.dumps({'cells':m['unique_source_cells'],'tables':m['typed_tables']}))
