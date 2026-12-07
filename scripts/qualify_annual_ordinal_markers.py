"""Bounded same-edition published marker meaning; no automatic measurement-quality claim."""
import argparse,collections,hashlib,json,re
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();out=a.output.resolve();assert out.is_relative_to(ROOT)
    base=ROOT/'output/cleaning-20261119/annual';ledgerpath=base/'daily-footnote-supplement-v1/page-resolution-ledger.json';ledger=json.loads(ledgerpath.read_text(encoding='utf8'));recovered=[r for r in ledger if r['status']=='RECOVERED_SOURCE_GRID']
    sourcepath=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json';sources=json.loads(sourcepath.read_text(encoding='utf8'))['records'];out.mkdir(parents=True,exist_ok=False)
    definitions=[];notes=[];editions=[];qualifications=[]
    for source in sources:
        targets=[r for r in recovered if r['source_sha256']==source['sha256']]
        if not targets:
            editions.append({'year':source['year'],'source_sha256':source['sha256'],'recovered_pages':0,'status':'NO_RECOVERED_MARKER_PAGES_IN_THIS_SUPPLEMENT'});continue
        assert sha(ROOT/source['raw_path'])==source['sha256'];found={}
        with pymupdf.open(ROOT/source['raw_path'])as doc:
            for page_no,page in enumerate(doc,1):
                text=page.get_text();normalized=' '.join(text.split());page_sha=hashlib.sha256(text.encode()).hexdigest()
                for parameter,table in [('water_level','1.2'),('discharge','1.3')]:
                    if not re.search(r'табл\.?\s*'+re.escape(table)+r'\b',normalized,re.I):continue
                    regex=(r'Знак\s*\(\s*I\s*\)[^.]{0,300}номера поста[^.]{0,350}пояснен[^.]{0,200}\.'if parameter=='water_level'else r'На наличие частных пояснений[^.]{0,250}знак[^.]{0,180}номера поста\.')
                    match=re.search(regex,normalized,re.I)
                    if match:
                        entry={'source_year':source['year'],'source_sha256':source['sha256'],'source_url':source['url'],'parameter':parameter,'source_table':table,'source_page':page_no,'native_text_sha256':page_sha,'native_page_text':text,'excerpt':match[0],'excerpt_normalization':'WHITESPACE_ONLY','published_marker_spelling':'I','published_meaning':'STATION_HAS_SPECIFIC_EXPLANATORY_NOTES_AT_SECTION_END'}
                        definitions.append(entry);found[parameter]=entry
                if re.search(r'Пояснения\s+к\s+таблице\s+1\.[23]',text[:500],re.I):
                    notes.append({'source_year':source['year'],'source_sha256':source['sha256'],'source_page':page_no,'native_text_sha256':page_sha,'native_page_text':text,'status':'SECTION_NOTES_RETAINED_NOT_ALL_STATION_CONDITIONS_INTERPRETED'})
            for target in targets:
                typ=target['identity_proof']['typographic_ordinal_proof'];definition=found.get(target['parameter']);known=definition is not None and typ['source_marker']=='1'
                qualifications.append({'source_sha256':source['sha256'],'source_year':source['year'],'source_page':target['page'],'station_code':target['station_code'],'registry_ordinal':typ['registry_ordinal'],'parameter':target['parameter'],'records':target['cells'],'native_marker_text':typ['source_marker'],'status':'PUBLISHED_MARKER_REFERS_TO_SECTION_NOTES'if known else'MARKER_MEANING_UNCONFIRMED','definition_source_page':definition['source_page']if known else None,'definition_native_text_sha256':definition['native_text_sha256']if known else None,'encoding_caveat':'Native raised digit1 corresponds positionally to the station marker described as I in the printed guide; it is not interpreted as numbered note1.','measurement_quality':'REQUIRES_STATION_AND_PERIOD_SPECIFIC_NOTE_REVIEW','dwh_eligible':False})
        editions.append({'year':source['year'],'source_sha256':source['sha256'],'recovered_pages':len(targets),'recovered_cells':sum(t['cells']for t in targets),'published_parameter_definitions':sorted(found),'status':'BOUNDED_SAME_EDITION_REVIEW'})
        print(source['year'],len(targets),sorted(found),flush=True)
    for name,data in [('published-marker-definitions.json',definitions),('section-notes-context.json',notes),('edition-review.json',editions),('candidate-page-qualification.json',qualifications)]:
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    manifest={'status':'SOURCE_QUALIFICATION_SIDECAR_NO_DATA_MUTATION','source_ledger':{'path':ledgerpath.relative_to(ROOT).as_posix(),'sha256':sha(ledgerpath)},'source_receipt':{'path':sourcepath.relative_to(ROOT).as_posix(),'sha256':sha(sourcepath)},'edition_inventory_count':len(editions),'affected_editions':sum(e['recovered_pages']>0 for e in editions),'page_qualification_counts':dict(collections.Counter(q['status']for q in qualifications)),'covered_cells':sum(q['records']for q in qualifications),'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)}for p in out.iterdir()],'limitations':['Generic marker means consult section notes; it does not itself mean low quality, interpolation, or direct measurement.','Source notes may be station- and period-specific. No blanket hydropotential suitability claim.','Native1 versus printedI encoding distinction retained explicitly.','No DWH/KG write and no alteration of frozen candidates.']}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
if __name__=='__main__':main()
