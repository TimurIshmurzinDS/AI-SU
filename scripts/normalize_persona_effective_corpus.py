"""Strict version selection and fresh-only typed normalization; never changes raw/DWH.

Unverified historical responses stay in the inventory as provisional. They are not
silently promoted to fresh data by their previous normalization or nonempty count.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys, tempfile
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.normalize_persona_closure import (BASE,FOLDERS,sha,canonical_bytes,header_paths,
    identity_context,resolve_station,physical_spec,typed_cell as baseline_typed_cell,period_metadata,reconcile_physical,proof,name_key)
from scripts.reconcile_persona_provider_errors import OUTPUT as PROVIDER_ERRORS,REASON as PROVIDER_ERROR_REASON,repeated_provider_errors
UNIT_PROOF=BASE/'unit-proofs/persona-temperature.json'
PRECIP_UNIT_PROOF=BASE/'unit-proofs/persona-precipitation.json'

def typed_cell(raw,header):
    result=baseline_typed_cell(raw,header)
    if result['unit']=='degC' and not re.search(r'°\s*[CcСс]|цельси',' '.join(header),re.I):
        result['unit']='degree_unspecified';result['loader_eligible']=False
    return result

@lru_cache(maxsize=1)
def temperature_unit_proof():
    data=json.loads(UNIT_PROOF.read_text(encoding='utf8'));source=ROOT/data['source_path']
    require(sha(source)==data['source_sha256'],'Temperature unit source SHA changed')
    raw=json.loads(source.read_text(encoding='utf8'))
    require(data['exact_heading']in raw[data['source_element']]['text'],'Temperature unit heading missing')
    require('1.1.'in data['exact_heading'] and re.search(r'°\s*[CcСс]',data['exact_heading']),'Celsius unit not explicit')
    require(data['table_unit_mapping']=={'spr_temp_01':'degC'},'Unsupported unit transfer')
    return {**proof(UNIT_PROOF),'source_path':data['source_path'],'source_sha256':data['source_sha256'],'source_element':data['source_element'],'exact_heading':data['exact_heading']}

@lru_cache(maxsize=1)
def precipitation_unit_proof():
    data=json.loads(PRECIP_UNIT_PROOF.read_text(encoding='utf8'));source=ROOT/data['source_path']
    require(sha(source)==data['source_sha256'],'Precipitation unit source SHA changed')
    raw=json.loads(source.read_text(encoding='utf8'))
    require(data['exact_heading']in raw[data['source_element']]['text'],'Precipitation unit heading missing')
    require('2.1.'in data['exact_heading'] and '(мм)'in data['exact_heading'],'Exact precipitation mm unit not proved')
    require(data['table_unit_mapping']=={'spr_precip_2_1':'mm'},'Unsupported precipitation unit transfer')
    return {**proof(PRECIP_UNIT_PROOF),'source_path':data['source_path'],'source_sha256':data['source_sha256'],'source_element':data['source_element'],'exact_heading':data['exact_heading']}

def require(condition,message):
    if not condition:raise ValueError(message)

def request_key(request):
    return hashlib.sha256(canonical_bytes([request['table'],request['inputs']])).hexdigest()

def validate_fresh(raw,request,receipt):
    require(raw['source_inputs']==request['inputs'],'Full input mismatch')
    if receipt['status']=='SOURCE_RETURNED_NULL_WIDGET_NOT_ABSENCE_PROOF':
        render=raw['source_render']
        require(render['x_null'] and render['server_value']['x'] is None and render['generation']>raw['output_generation_before'],'Unproven NULL render')
        require(receipt['rows'] is None,'NULL widget incorrectly counted as zero')
        return
    require('transport'in raw and 'freshness_pair'in raw,'Baseline provisional response lacks fresh proof')
    for t in (raw['transport'],raw['freshness_pair']['first_transport']):
        require(t['request']['draw']==t['response']['draw'] and t['request']['draw']>t['before_draw'],'Stale draw')
        require(t['request']['length']==-1 and t['output_generation_after']>t['output_generation_before'],'Stale output generation')
    require(len(raw['rows'])==receipt['rows']==raw['info']['recordsDisplay']==raw['transport']['response']['recordsFiltered'],'Truncated response')
    pair=raw['freshness_pair'];require(pair['first_rows_sha256']==pair['second_rows_sha256'],'Unstable consecutive frames')
    actual=hashlib.sha256(json.dumps(raw['rows'],ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    require(actual==pair['second_rows_sha256'],'Fresh row content hash mismatch')

def select_version(old,new):
    if new is None:return old
    if new.get('provider_blocked'):
        require(old['key']==new['key'] and new['fresh']is False,'Blocked request cannot be fresh')
        return new
    require(old['key']==new['key'] and new['fresh'],'Invalid supersession inputs/freshness')
    return new

def validate_blocked(entry):
    require(entry['status']==PROVIDER_ERROR_REASON and entry['fresh_error_event_verified']is False and entry['fresh_data_available']is False and entry['data_absence_proven']is False and entry['rows']is None,'Invalid provider-blocked disposition')
    for key in ('plan_proof','failure_log_proof'):
        require(sha(ROOT/entry[key]['path'])==entry[key]['sha256'],'Provider-error evidence SHA drift')
    attempts=[json.loads(line)for line in (ROOT/entry['failure_log_proof']['path']).read_text(encoding='utf8').splitlines()]
    require(entry['attempts']==repeated_provider_errors(entry['request'],attempts) and len(entry['attempts'])>=2,'Repeated exact input/provider error proof missing')
    return entry

def blocked_version(entry,ledger_path=None):
    validate_blocked(entry)
    ledger=Path(ledger_path)if ledger_path is not None else PROVIDER_ERRORS
    if not ledger.is_absolute():ledger=ROOT/ledger
    return {'key':request_key(entry['request']),'fresh':False,'request':entry['request'],'path':ledger,'proof_path':ledger,'raw':{},'receipt':{},'provider_blocked':entry}

def implicit_selectors(raw,request):
    return [c for c in raw.get('controls',[]) if ('station'in c['id'] or c['id'].startswith('stn_')) and c['id']not in request['inputs']]

def station_header(header):
    compact=re.sub(r'\s+','',' '.join(header)).casefold()
    return any(x in compact for x in ('станци','station'))

def reviewed_physical_spec(table,header,column):
    if table in ('01','ej_01') and not re.search(r'°\s*[CcСс]|цельси',' '.join(header),re.I):return None
    if table=='spr_temp_01':
        spec=physical_spec(table,header,column)
        return {**spec,'unit_proof':temperature_unit_proof()}if spec else None
    if table=='spr_precip_2_1':
        spec=physical_spec(table,header,column)
        return {**spec,'unit_proof':precipitation_unit_proof()}if spec else None
    if table not in ('04','ej_04'):return physical_spec(table,header,column)
    if len(header)!=2 or re.sub(r'[,\s]+',' ',header[0].strip().casefold())!='скорость ветра м/с':return None
    statistic={'сред.':'mean','макс.':'source_maximum'}.get(header[1].strip().casefold())
    if statistic is None:return None
    return {'parameter_id':'wind_speed_'+statistic,'unit':'m/s','aggregation_period':'calendar_period',
        'semantics_basis':'EXACT_SOURCE_WIND_SPEED_M_PER_S_HEADER_AND_MEAN_OR_MAX_LEAF'}

def cutoff_date(table,inputs,day,snapshot):
    if table!='19':return None
    require(re.fullmatch(r'\d{1,2}',str(day).strip()) is not None,'Unparsed source day')
    result=date(int(inputs['syear_19']),int(inputs['smonth_19']),int(str(day).strip()))
    require(result<=date.fromisoformat(snapshot),'AFTER_SNAPSHOT')
    return result.isoformat()

def resolve_selector(request,stations,names,regions,row_name=None):
    code=request['station_id'];require(code in stations,'Selector station outside reviewed boundary')
    require(request['canonical_entity_id']==stations[code]['canonical_entity_id'],'Canonical selector mismatch')
    label=request['source_option_label'];candidates=set(names.get(name_key(label),set()))
    region=request['inputs'].get('region_'+request['table'])
    if len(candidates)>1 and region:candidates&=set(regions.get(region,{}))
    require(candidates=={code},'Selector identity ambiguous or unproven')
    selectors=[v for k,v in request['inputs'].items() if 'station'in k or k.startswith('stn_')]
    require(len(selectors)==1 and name_key(selectors[0])==name_key(label),'Selector value does not match proved name')
    if row_name is not None:require(name_key(row_name)==name_key(label),'Source row disagrees with selected station')
    return code

def read_response(folder,request,fresh):
    path=folder/'raw'/(request['id']+'.json');p=path.with_name(path.name+'.proof.json')
    if not p.exists():return None
    receipt=json.loads(p.read_text(encoding='utf8'));raw=json.loads(path.read_text(encoding='utf8'))
    require(receipt['sha256']==sha(path) and receipt['bytes']==path.stat().st_size,'Raw SHA/size mismatch')
    require(receipt['request']==request and receipt['requested_inputs']==request['inputs']==raw['source_inputs'],'Exact request mismatch')
    if fresh:
        require(receipt['plan_sha256']==sha(folder/'request-plan.json'),'Plan SHA mismatch')
        if 'dynamic_inventory_path'in request:
            invpath=ROOT/request['dynamic_inventory_path'];require(sha(invpath)==request['dynamic_inventory_sha256'],'Dynamic station evidence SHA mismatch')
            inv=json.loads(invpath.read_text(encoding='utf8'));matches=[]
            for variant in inv['variants']:
                if variant['requested_region']!=request['inputs'].get('region_'+request['table']):continue
                for control in variant['controls']:
                    if control['id']in request['inputs'] and ('station'in control['id']or control['id'].startswith('stn_')):
                        option=control['options'].get(request['inputs'][control['id']])
                        if option and option.get('label')==request['source_option_label']:matches.append(option)
            require(matches,'Requested station absent from exact source options')
        validate_fresh(raw,request,receipt)
    return {'key':request_key(request),'fresh':fresh,'request':request,'path':path,'proof_path':p,'raw':raw,'receipt':receipt}

def inventory(provider_errors_path=None):
    baseline=[];corrected={};additional=[];pending=[];plans=[]
    blocked={}
    ledger_path=Path(provider_errors_path)if provider_errors_path is not None else PROVIDER_ERRORS
    if not ledger_path.is_absolute():ledger_path=ROOT/ledger_path
    if ledger_path.exists():
        ledger=json.loads(ledger_path.read_text(encoding='utf8'))
        blocked={(e['folder'],e['request']['id']):validate_blocked(e)for e in ledger['blocked_requests']}
    for name in FOLDERS:
        folder=BASE/name;plan=json.loads((folder/'request-plan.json').read_text(encoding='utf8'));plans.append(proof(folder/'request-plan.json'))
        for r in plan['requests']:
            v=read_response(folder,r,False);require(v is not None,'Missing baseline response');baseline.append(v)
    old_by_path={v['path'].resolve():v for v in baseline}
    for name in ('persona-empty-corrections','persona-station-corrections','persona-physical-followup','persona-wind-followup'):
        if not (BASE/name/'request-plan.json').exists():continue
        folder=BASE/name;plan=json.loads((folder/'request-plan.json').read_text(encoding='utf8'));plans.append(proof(folder/'request-plan.json'))
        require(plan.get('snapshot_date','2026-11-18')=='2026-11-18','Unreviewed snapshot')
        for r in plan['requests']:
            v=read_response(folder,r,True)
            if v is None:
                disposition=blocked.get((name,r['id']))
                if disposition:
                    require(disposition['request']==r,'Blocked request metadata mismatch');v=blocked_version(disposition,ledger_path=ledger_path)
                else:pending.append({'folder':name,'request_id':r['id']});continue
            if 'supersedes'in r:
                s=r['supersedes'];oldpath=(ROOT/s['source_path']).resolve();require(oldpath in old_by_path,'Unknown superseded source')
                old=old_by_path[oldpath];require(sha(oldpath)==s['source_sha256'],'Superseded SHA drift')
                require(s['original_request']==old['request'],'Superseded original request metadata mismatch')
                require(oldpath not in corrected,'Multiple corrected versions require explicit review')
                corrected[oldpath]=select_version(old,v)
            else:additional.append(v)
    selected=[select_version(v,corrected.get(v['path'].resolve()))for v in baseline]+additional
    return selected,pending,plans

def frozen_inventory(folder):
    folder=Path(folder).resolve();manifest=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    for a in manifest['artifacts']:require(sha(folder/a['path'])==a['sha256'],'Frozen artifact SHA mismatch')
    for a in manifest['plan_proofs']+manifest['identity_proofs']:require(sha(ROOT/a['path'])==a['sha256'],'Frozen identity/plan SHA mismatch')
    selected=[]
    for line in (folder/'effective-requests.jsonl').read_text(encoding='utf8').splitlines():
        entry=json.loads(line);path=ROOT/entry['source']['path'];require(sha(path)==entry['source']['sha256'],'Frozen raw SHA mismatch')
        require(sha(ROOT/entry['receipt']['path'])==entry['receipt']['sha256'],'Frozen receipt SHA mismatch')
        fresh=entry['freshness_proven']
        require(isinstance(fresh,bool),'Missing explicit freshness boolean')
        if entry.get('provider_blocked'):
            require(fresh is False and entry['normalization_included']is False,'Blocked response promoted to data')
            selected.append(blocked_version(entry['provider_blocked'],ledger_path=path));continue
        require(fresh or entry['status']=='BASELINE_PROVISIONAL_NOT_REVALIDATED','Provisional baseline mislabeled fresh')
        selected.append(read_response(path.parent.parent,entry['request'],fresh))
    return selected,json.loads((folder/'pending-requests.json').read_text(encoding='utf8')),manifest['plan_proofs']

def normalize(output,allow_partial=False,replay_from=None,provider_errors_path=None):
    output=Path(output).resolve();require(output.is_relative_to(BASE.parent/'cleaning-20261119'),'Isolated output namespace required')
    selected,pending,plans=frozen_inventory(replay_from)if replay_from else inventory(provider_errors_path);require(allow_partial or not pending,'Acquisition incomplete; explicit --allow-partial required')
    scope,stations,names,regions,identity_proofs=identity_context();counts=Counter();candidates=[];schemas={};snapshot='2026-11-18';coverage={}
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='effective-')as temp:
        dest=Path(temp)
        with (dest/'effective-requests.jsonl').open('wb')as audit,(dest/'cells.jsonl').open('wb')as cells,(dest/'quarantine.jsonl').open('wb')as q:
            for v in selected:
                r=v['request'];raw=v['raw'];source=proof(v['path']);counts['effective_requests']+=1
                implicit=implicit_selectors(raw,r)
                table_coverage=coverage.setdefault(r['table'],Counter())
                table_coverage['selected_requests']+=1
                table_coverage['source_provider_blocked'if v.get('provider_blocked')else'fresh_explicit_inputs'if v['fresh']and not implicit else'fresh_implicit_selector_excluded'if v['fresh']else'provisional_baseline']+=1
                audit.write(canonical_bytes({'key':v['key'],'request':r,'source':source,'receipt':proof(v['proof_path']),
                    'actual_unrequested_station_controls':implicit,'regional_coverage_provisional':bool(implicit),'freshness_proven':v['fresh'],'provider_blocked':v.get('provider_blocked'),
                    'status':PROVIDER_ERROR_REASON if v.get('provider_blocked')else'BASELINE_PROVISIONAL_NOT_REVALIDATED'if not v['fresh']else'FRESH_IMPLICIT_STATION_COVERAGE_UNRESOLVED'if implicit else'FRESH_VERIFIED','normalization_included':v['fresh'] and not implicit})+b'\n')
                if v.get('provider_blocked'):counts['source_provider_blocked_requests']+=1;continue
                if not v['fresh']:counts['baseline_provisional_requests']+=1;continue
                counts['fresh_requests']+=1
                if implicit:counts['implicit_station_requests_excluded']+=1;continue
                if 'rows'not in raw:counts['source_null_widgets_not_absence']+=1;continue
                counts['fresh_source_rows']+=len(raw['rows'])
                if not raw['rows']:counts['fresh_empty_not_absence']+=1
                table=r['table'];headers=header_paths(raw.get('header_html'));schema={'table':table,'headers':headers,'caption':raw.get('caption'),'header_html':raw.get('header_html')}
                sid=hashlib.sha256(canonical_bytes(schema)).hexdigest();schemas[sid]=schema
                period=period_metadata(table,r['inputs']);region=r['inputs'].get('region_'+table,'ALL')
                for ri,row in enumerate(raw['rows']):
                    try:
                        require(isinstance(row,list) and len(row)==len(headers) and headers,'HEADER_ROW_WIDTH_MISMATCH')
                        obsdate=cutoff_date(table,r['inputs'],row[0],snapshot)
                        if 'station_id'in r:code=resolve_selector(r,stations,names,regions,None if table=='19'else row[0]);identity='EXACT_REVIEWED_STATION_SELECTOR'
                        else:
                            require(station_header(headers[0]),'FIRST_COLUMN_NOT_STATION')
                            code,identity=resolve_station(row[0],region,stations,names,regions);require(code is not None,identity)
                    except ValueError as e:
                        reason=str(e);counts['quarantined_rows']+=1;counts['quarantine_'+reason]+=1
                        q.write(canonical_bytes({'source':source,'row_index':ri,'raw_row':row,'reason':reason,'schema_id':sid})+b'\n');continue
                    counts['matched_rows']+=1
                    for ci,value in enumerate(row[1:],1):
                        cell={**typed_cell(value,headers[ci]),'loader_eligible':False,'station_id':code,'entity_id':stations[code]['canonical_entity_id'],
                            'identity_basis':identity,'table_id':table,'schema_id':sid,'source_header':headers[ci],'source_path':source['path'],'source_sha256':source['sha256'],
                            'request_inputs':r['inputs'],'row_index':ri,'column_index':ci,'raw_row':row,'period':period,'observation_date':obsdate,
                            'time_basis':'TRUE_SOLAR_TIME_SOURCE_INTERVALS_NOT_UTC'if table=='19'else None,'snapshot_cutoff':snapshot,'freshness_status':'FRESH_VERIFIED'}
                        cells.write(canonical_bytes(cell)+b'\n');counts['typed_source_cells']+=1
                        spec=reviewed_physical_spec(table,headers[ci],ci)
                        # Do not attribute a full current month/year statistic to the snapshot cutoff.
                        complete=period['period_end'] is None or period['period_end']<=snapshot
                        if spec and complete and (cell['missing']or cell['value_numeric']is not None):
                            if spec['unit']in ('mm','m/s')and cell['value_numeric']is not None and cell['value_numeric']<0:continue
                            item={**cell,**spec};item['key']=hashlib.sha256(canonical_bytes([code,spec['parameter_id'],period,spec['aggregation_period']])).hexdigest();candidates.append(item)
        clean,conflicts=reconcile_physical(candidates)
        for file,rows in [('physical-observations.jsonl',clean),('conflicts.jsonl',conflicts)]:
            with (dest/file).open('wb')as f:
                for row in rows:row['loader_eligible']=file.startswith('physical');f.write(canonical_bytes(row)+b'\n')
        counts.update(physical_candidates=len(candidates),physical_records=len(clean),conflicting_candidates_excluded=len(conflicts))
        (dest/'schemas.json').write_bytes(canonical_bytes(schemas));(dest/'pending-requests.json').write_bytes(canonical_bytes(pending))
        manifest={'status':'COMPLETE_WITH_SOURCE_GAPS'if not pending and counts['source_provider_blocked_requests']else'FRESH_SUBSET_NORMALIZED_WITH_PROVISIONAL_BASELINE','scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'snapshot_cutoff':snapshot,
            'counts':dict(counts),'pending_requests':len(pending),'plan_proofs':plans,'identity_proofs':identity_proofs,
            'request_coverage_by_table':{k:dict(v)for k,v in sorted(coverage.items())},'reviewed_physical_tables':['01','07','ej_01','ej_07','spr_temp_01','spr_precip_2_1','04','ej_04'],
            'adapter_proofs':[proof(Path(__file__)),proof(ROOT/'scripts/normalize_persona_closure.py')],'temperature_unit_proof':temperature_unit_proof(),'precipitation_unit_proof':precipitation_unit_proof(),
            'artifacts':[{'path':p.name,'sha256':sha(p),'bytes':p.stat().st_size}for p in sorted(dest.iterdir())],
            'limitations':['No DWH/KG writes.','Provisional baseline excluded from fresh normalized records.','Unknown semantics remain typed cells, never observations.','Empty/NULL widget is not absence.','Conflicting physical keys all excluded; raw values preserved.','Original raw remains immutable; exact request version replacement, never averaging.']}
        (dest/'manifest.json').write_bytes(canonical_bytes(manifest))
        if output.exists():require({p.name:sha(p)for p in output.iterdir()}=={p.name:sha(p)for p in dest.iterdir()},'Immutable output differs');replay=True
        else:os.rename(dest,output);replay=False
    print(json.dumps({'output':str(output),'replay':replay,'counts':dict(counts),'pending':len(pending)}));return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--allow-partial',action='store_true');p.add_argument('--replay-from',type=Path);p.add_argument('--provider-errors',type=Path,default=None);a=p.parse_args();normalize(a.output,a.allow_partial,a.replay_from,a.provider_errors)
