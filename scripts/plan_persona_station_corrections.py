"""Source-enumerated station selectors, exact reviewed identities, immutable request plan."""
import hashlib,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.normalize_persona_closure import BASE,identity_context,name_key,canonical_bytes,sha

def resolve_option(label,region,names,stations,regions):
    candidates=set(names.get(name_key(label),set()))
    if len(candidates)>1 and region:candidates &= set(regions.get(region,{}))
    if len(candidates)!=1:return None,'AMBIGUOUS_OR_UNRESOLVED_SOURCE_OPTION'
    code=next(iter(candidates))
    return (code,'EXACT_REVIEWED_SOURCE_IDENTITY') if code in stations else (None,'OUTSIDE_REVIEWED_SCOPE_IDENTITY')

def main():
    folder=BASE/'persona-station-controls-v2';inventory=json.loads((BASE/'inventory/app_persona.json').read_text(encoding='utf8'))
    required={x['id'] for x in inventory['tabs'] if x['id'].startswith('tab_')}
    files={p.stem:p for p in folder.glob('tab_*.json')}
    if required!=files.keys():raise ValueError(f'Incomplete dynamic inventory: {len(files)}/{len(required)}')
    scope,stations,names,regions,identity_proofs=identity_context();requests=[];excluded=[];proofs=[];seen=set()
    for tab,path in sorted(files.items()):
        d=json.loads(path.read_text(encoding='utf8'));proofs.append({'path':str(path.relative_to(ROOT)),'sha256':sha(path)})
        if not d['has_station_selector']:continue
        variants=d['variants'];regional=[v for v in variants if v['requested_region']]
        for variant in regional or variants[:1]:
            controls={c['id']:c for c in variant['controls']};station_controls=[c for k,c in controls.items() if 'station' in k or k.startswith('stn_')]
            if len(station_controls)!=1:raise ValueError('Multiple unreviewed station selectors')
            station_control=station_controls[0];region=variant['requested_region'];table=tab.removeprefix('tab_')
            for value,option in station_control['options'].items():
                code,status=resolve_option(option.get('label',value),region,names,stations,regions)
                if not code:
                    excluded.append({'tab':tab,'region':region,'option_value':value,'option_label':option.get('label'),'reason':status});continue
                inputs={station_control['id']:value}
                if region:inputs['region_'+table]=region
                periods=[{}]
                if table=='19':
                    years=controls['syear_19']['options'];months=controls['smonth_19']['options']
                    periods=[{'syear_19':year,'smonth_19':month} for year in sorted(years,key=int)for month in sorted(months,key=int)if(int(year),int(month))<=(2026,11)]
                elif any('year' in k or 'month' in k for k in controls):raise ValueError('Unreviewed temporal selector: '+tab)
                for period in periods:
                    inp={**inputs,**period};key=canonical_bytes([table,inp])
                    if key in seen:continue
                    seen.add(key);rid=table+'-'+code+'-'+hashlib.sha256(key).hexdigest()[:16]
                    requests.append({'id':rid,'table':table,'tab':tab,'inputs':inp,'station_id':code,
                        'canonical_entity_id':stations[code]['canonical_entity_id'],'identity_basis':status,
                        'source_option_label':option.get('label',value),'dynamic_inventory_path':str(path.relative_to(ROOT)),
                        'dynamic_inventory_sha256':sha(path),'current_partial_period':period.get('syear_19')=='2026' and period.get('smonth_19')=='11'})
    out=BASE/'persona-station-corrections';out.mkdir(exist_ok=True)
    result={'source_url':'http://ecodata.kz:3838/app_persona/','snapshot_date':'2026-11-18','scope_id':scope['scope_id'],
        'boundary_sha256':scope['boundary_sha256'],'identity_proofs':identity_proofs,'dynamic_inventory_proofs':proofs,
        'requests':requests,'excluded_source_options':excluded,'request_count_by_table':dict(Counter(r['table']for r in requests)),
        'limitations':['Only exact existing reviewed identities; no fuzzy station match.','Declared source periods are requests, not proof that data exist.','No baseline files or DWH/KG changed.']}
    p=out/'request-plan.json';data=canonical_bytes(result)
    if p.exists():assert p.read_bytes()==data
    else:p.write_bytes(data)
    print(json.dumps({'path':str(p),'requests':len(requests),'by_table':result['request_count_by_table'],'excluded_options':len(excluded),'sha256':sha(p)}))
if __name__=='__main__':main()
