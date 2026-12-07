"""Immutable all-book table1.4 staging, no DWH or KG writes."""
import argparse,collections,gzip,hashlib,io,json,os,re,sys,tempfile
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
sys.path.insert(0,str(ROOT))
from src.facts.adapters.annual_measured_discharge import VERSION,extract_page
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
from scripts.basin_analysis_scope import load_analysis_scope

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def encoded(data):return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')

def arguments(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    p.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    p.add_argument('--output',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/measured-discharge-v4')
    return p.parse_args(argv)

def main():
    args=arguments()
    out=args.output if args.output.is_absolute()else ROOT/args.output
    source_path=args.source_receipt if args.source_receipt.is_absolute()else ROOT/args.source_receipt
    scope_path=args.scope_manifest if args.scope_manifest.is_absolute()else ROOT/args.scope_manifest
    out=out.resolve()
    if not out.is_relative_to(ROOT):raise ValueError('Output outside workspace')
    scope=load_analysis_scope(scope_path)
    sources=json.loads(source_path.read_text(encoding='utf8'))['records']
    stations,boundary,proofs=reviewed_stations(ROOT,[],scope_path)
    station_map={s['station_code']:s for s in stations}
    out.parent.mkdir(parents=True,exist_ok=True)
    counts=collections.Counter();reasons=collections.Counter();inventory=[];quarantine=[];books=[];registries=[];keys=collections.defaultdict(list)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='measured-') as tmp:
        temp=Path(tmp)
        with (temp/'measurements.jsonl.gz').open('wb') as raw_sink,gzip.GzipFile(filename='',mode='wb',fileobj=raw_sink,mtime=0) as sink:
            for source in sources:
                path=ROOT/source['raw_path'];assert sha(path)==source['sha256']
                bookcount=0;mentions=0
                with pymupdf.open(path)as doc:
                    registry=extract_ordinal_registry(doc,source['year'],source['sha256'])
                    registries.append({'year':source['year'],'source_sha256':source['sha256'],'registry':registry})
                    for index,page in enumerate(doc):
                        text=page.get_text()
                        if not re.search(r'таблица\s*\.?\s*1\.4\b',text,re.I):continue
                        mentions+=1
                        item={'source_year':source['year'],'source_page':index+1,'source_sha256':source['sha256'],'source_url':source['url'],'source_path':source['raw_path']}
                        try:
                            result=extract_page(page,source['year'],registry)
                            n=0
                            for rejected in result['rejected']:
                                quarantine.append({**item,**rejected});reasons[rejected['reason']]+=1
                            for record in result['records']:
                                code=record['station_code']
                                if code not in station_map:
                                    quarantine.append({**item,**record,'reason':'STATION_NOT_IN_REVIEWED_SCOPE_REGISTRY'})
                                    reasons['STATION_NOT_IN_REVIEWED_SCOPE_REGISTRY']+=1;continue
                                key=(source['sha256'],code,record['measurement_number'],record['date'],record['cross_section_location'])
                                candidate_id='annual_spot_'+hashlib.sha256(encoded([*key,index+1,record['row_y']])).hexdigest()
                                keys[key].append(candidate_id)
                                record.update(item,canonical_entity_id=station_map[code]['canonical_entity_id'],
                                    source_asset_id=source['asset_id'],source_table='1.4',scope_id=scope['scope_id'],
                                    boundary_sha256=boundary,extractor_version=VERSION,dwh_eligible=False,
                                    header_text=result['header_text'],
                                    candidate_id=candidate_id,
                                    review_gate='SOURCE_FLAGS_AND_MEASUREMENT_METHOD_REVIEW; NEVER_DAILY_MEAN')
                                sink.write(encoded(record)+b'\n');n+=1;bookcount+=1;counts['spot_measurement_records']+=1
                                for flag in record['review_flags']:counts['review_'+flag]+=1
                                for measurement in record['measurements'].values():counts['cell_'+measurement['status']]+=1
                            inventory.append({**item,'status':'ROW_GRID_PROCESSED','scoped_records':n,'row_quarantine':len(result['rejected']),'header_text':result['header_text']})
                        except ValueError as e:
                            reason=str(e);quarantine.append({**item,'reason':reason,'native_page_text':text});reasons[reason]+=1
                            inventory.append({**item,'status':'PAGE_QUARANTINED','reason':reason})
                    books.append({**source,'table_1_4_page_mentions':mentions,'scoped_spot_records':bookcount,'pages':len(doc)})
                print(source['year'],bookcount,flush=True)
        duplicates=[{'source_key':list(key),'candidate_ids':ids,'status':'REPEATED_SOURCE_MEASUREMENT_KEY_REQUIRES_REVIEW'} for key,ids in keys.items() if len(ids)>1]
        counts['duplicate_source_key_groups']=len(duplicates)
        for name,data in [('page-inventory.json',inventory),('quarantine.json',quarantine),('source-books.json',books),('ordinal-registries.json',registries),('duplicate-source-keys.json',duplicates)]:
            (temp/name).write_bytes(encoded(data))
        manifest={'status':'SOURCE_TYPED_STAGING_REQUIRES_REVIEW','scope_id':scope['scope_id'],'boundary_sha256':boundary,
            'scope_manifest':{'path':str(scope_path.relative_to(ROOT)),'sha256':sha(scope_path)},
            'source_receipt':{'path':str(source_path.relative_to(ROOT)),'sha256':sha(source_path)},'registry_proofs':proofs,
            'source_book_count':len(books),'table_mention_pages':len(inventory),'counts':dict(counts),'quarantine_reason_counts':dict(reasons),
            'adapter_sha256':sha(ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_measured_discharge.py'),'runner_sha256':sha(__file__),
            'artifacts':[{'name':p.name,'sha256':sha(p),'bytes':p.stat().st_size}for p in sorted(temp.iterdir())],
            'limitations':['Spot measurements are not daily mean discharge and must not be integrated as daily runoff.',
             'Date is source date; missing clock remains null; timezone unknown.',
             'Source flags, partial-section IDs, river conditions and measurement/calculation method retained verbatim.',
             'Missing values never replaced by zero; local level is not absolute elevation.',
             'Unsupported page layouts, explanations and out-of-scope stations remain explicitly inventoried.',
             'No DWH or KG writes.']}
        (temp/'manifest.json').write_bytes(encoded(manifest))
        replay=out.exists()
        if replay:assert {p.name:sha(p)for p in temp.iterdir()}=={p.name:sha(p)for p in out.iterdir()}
        else:os.rename(temp,out)
    print(json.dumps({'output':str(out),'replay':replay,'counts':dict(counts),'reasons':dict(reasons),'manifest_sha256':sha(out/'manifest.json')}))

if __name__=='__main__':main()
