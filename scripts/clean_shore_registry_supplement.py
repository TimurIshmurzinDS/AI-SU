"""Recover omitted native shoreline cells without fabricating provider identities."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_shore_registry_supplement import VERSION,recover_registry,extract_source_only
from src.facts.adapters.annual_shore_temperature import shore_identity,shore_site_status,section_year
from src.facts.adapters.annual_water_temperature import temperature_cell
from scripts.clean_annual_shore_temperature import checked_aliases,sha
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def write(p,value):
    with p.open('x',encoding='utf-8')as f:json.dump(value,f,ensure_ascii=False,indent=2)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path);ap.add_argument('--years',nargs='+',type=int,default=[2012,2015]);ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json');ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');a=ap.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sources=json.loads(a.source_receipt.read_text(encoding='utf-8'))['records'];sources=[s for s in sources if s['year']in a.years]
    if {s['year']for s in sources}!=set(a.years):raise ValueError('Requested source book missing')
    aliaspath=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/reviewed-waterbody-aliases.json';aliases=checked_aliases(aliaspath)
    stations,boundary,identityproofs=reviewed_stations(ROOT,[],a.scope_manifest);providers={s['station_code']:s for s in stations}
    inventory=[];conflicts=[];registries=[];counts=collections.Counter();keys=set();books=[]
    with gzip.open(a.output/'native-shore-candidates.jsonl.gz','wt',encoding='utf-8')as sink,gzip.open(a.output/'source-layout-placeholders.jsonl.gz','wt',encoding='utf-8')as layout:
        for source in sources:
            if sha(ROOT/source['raw_path'])!=source['sha256']:raise ValueError('Source SHA mismatch')
            bookcount=0
            with pymupdf.open(ROOT/source['raw_path'])as doc:
                registry,issues=recover_registry(doc,source['year'],source['sha256']);conflicts.extend(dict(i,source_sha256=source['sha256'])for i in issues);registries.append({'year':source['year'],'registry':registry})
                starts=[i for i,p in enumerate(doc)if re.search(r'Таблица\s+2\.6\b',p.get_text()[:300],re.I)and re.search(r'Температура\s+воды\s+у\s+берега',p.get_text()[:300],re.I)]
                if len(starts)!=1:raise ValueError('Ambiguous shore section boundary')
                start=starts[0];ends=[i for i in range(start+1,len(doc))if re.search(r'Пояснения\s+к\s+таблице\s+2\.6',doc[i].get_text()[:300],re.I)]
                if not ends:raise ValueError('Shore section end not confirmed')
                end=ends[0];family={'source_table':'2.6','publication_year':source['year'],'source_page':start+1,'source_sha256':source['sha256'],'native_header_text':doc[start].get_text()[:300],'section_end_page':end+1}
                for index in range(start+1,end):
                    page=doc[index];item={'publication_year':source['year'],'source_page':index+1,'source_sha256':source['sha256'],'source_path':source['raw_path']}
                    try:blocks,bad=extract_source_only(page,source['year'],family)
                    except (ValueError,TypeError)as exc:blocks=[];bad=[{'reason':str(exc),'native_page_text':page.get_text()}]
                    inventory.append(dict(item,blocks=len(blocks),quarantine=bad));words=page.get_text('words')
                    for block in blocks:
                        provider_code=None;canonical=None;status='SOURCE_ORDINAL_ONLY_NO_PROVIDER_IDENTITY';proof=block['identity_proof']
                        if registry:
                            try:
                                label,_=section_year(block.get('parser_section_label',block['source_section_label']),block['printed_header_year']);provider_code,proof=shore_identity(label,source['year'],'2.6',registry,aliases);proof['original_section_label']=block['source_section_label'];status=shore_site_status(proof['registry'],providers.get(provider_code),aliases)
                                if status=='EXACT_CODE_WATERBODY_AND_SITE':canonical=providers[provider_code]['canonical_entity_id']
                            except ValueError as exc:status='SOURCE_LABEL_NOT_EXACT_REGISTRY_MATCH';proof=dict(proof,registry_match_failure=str(exc))
                        for row in block['records']:
                            x0,y0,x1,y1=row['cell_bbox'];native=sorted([w for w in words if abs(w[1]-(y0+2))<=2 and x0<=(w[0]+w[2])/2<x1],key=lambda w:w[0]);cell=temperature_cell(' '.join(w[4]for w in native))
                            if any(row[k]!=v for k,v in cell.items()):raise ValueError('Native cell readback differs')
                            key=(source['sha256'],index+1,block['source_ordinal'],row['period_start'],row['temporal_grain'],row.get('source_month'),row.get('source_day'))
                            if key in keys:raise ValueError('Duplicate source cell key')
                            keys.add(key);counts[row['status']]+=1;counts['provider_code_confirmed'if provider_code else'provider_code_null']+=1;counts['canonical_confirmed'if canonical else'canonical_null']+=1;counts['grain:'+row['temporal_grain']]+=1;bookcount+=1
                            record=dict(row,**item,source_url=source['url'],source_ordinal=block['source_ordinal'],source_section_label=block['source_section_label'],printed_table=block['printed_table'],source_section='SHORE_TEMPERATURE_2.6',data_year=block['data_year'],printed_header_year=block['printed_header_year'],family_proof=family,source_quality_flags=block['source_quality_flags'],provider_station_code=provider_code,canonical_entity_id=canonical,identity_status=status,identity_proof=proof,unit='degC',parameter='shore_water_temperature',dwh_eligible=False,boundary_sha256=boundary,scope_status='SOURCE_BOOK_CONTEXT_REQUIRES_CONFIRMED_ENTITY_MEMBERSHIP',candidate_id=hashlib.sha256(json.dumps(key).encode()).hexdigest())
                            (layout if row['period_start']is None else sink).write(json.dumps(record,ensure_ascii=False)+'\n')
            books.append(dict(source,typed_cells=bookcount))
    for name,value in [('source-books.json',books),('page-inventory.json',inventory),('registry-year-conflicts.json',conflicts),('recovered-registries.json',registries)]:write(a.output/name,value)
    manifest={'status':'NATIVE_SOURCE_STAGING_VERIFIED_NO_DWH_WRITES','version':VERSION,'cells':len(keys),'native_cell_readbacks':len(keys),'counts':dict(counts),'source_proofs':[{'path':str(ROOT/s['raw_path']),'sha256':s['sha256']}for s in sources],'scope_proof':{'path':str(a.scope_manifest),'sha256':sha(a.scope_manifest)},'alias_proof':{'path':str(aliaspath),'sha256':sha(aliaspath)},'identity_proofs':identityproofs,'artifacts':[{'path':str(p),'sha256':sha(p)}for p in a.output.iterdir()],'code_proofs':[{'path':str(p),'sha256':sha(p)}for p in [Path(__file__),ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_shore_registry_supplement.py',ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_shore_temperature.py']],'limitations':['2015 printed registry2014 conflict retained; no provider identity assignment from that registry.','Source printed table1.7 inside explicit shore2.6 section retained with conflict flag.','Source ordinal/label is not a canonical entity or provider code.','14911 epoch/site conflict remains canonicalNULL.','All records review-gated, no DWH or graph writes.']}
    write(a.output/'manifest.json',manifest);print(json.dumps({'cells':len(keys),'counts':dict(counts),'manifest_sha256':sha(a.output/'manifest.json')}))
if __name__=='__main__':main()
