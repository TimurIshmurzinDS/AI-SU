"""Immutable same-book daily H/Q explanatory notes; no DWH writes or inferred dates."""
import argparse
import collections
import hashlib
import json
import re
from pathlib import Path
import pymupdf

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'output/cleaning-20261119/annual'
HEADER=re.compile(r'(?m)^[ \t]*(\d{1,3}(?:[ \t]*[а-я](?:,[а-я])?)?)[.]?[ \t]+(?=р\s*[.]|ручей\b|канал\b)',re.I)

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def tsha(s): return hashlib.sha256(s.encode('utf8')).hexdigest()
def read(p): return json.loads(p.read_text(encoding='utf8'))
def norm(s): return ''.join(c.casefold() for c in s if c.isalnum())

def split_notes(text):
    matches=list(HEADER.finditer(text));starts=[0]+[m.start() for m in matches]+[len(text)]
    return [(a,b,text[a:b]) for a,b in zip(starts,starts[1:]) if b>a]

def bind_note(text,proof,year):
    m=HEADER.match(text)
    if not m or m[1]!=str(proof['ordinal']): return False
    tail=text[m.end():];target=norm(proof['station_label']);seen='';end=None
    for i,c in enumerate(tail):
        if c.isalnum(): seen+=c.casefold()
        if not target.startswith(seen): return False
        if seen==target: end=i+1;break
    if end is None or (tail[end:end+1] and tail[end].isalnum()):return False
    rest=tail[end:]
    # A retrospective block belongs to its explicitly printed year, not the edition by default.
    explicit=re.match(r'[\s.,]*(19\d\d|20\d\d)\s*г',rest)
    return not explicit or int(explicit[1])==int(year)

def qualifiers(text):
    # Signals index source wording, not an assertion that every day has this method.
    patterns={'ONCE_DAILY_OBSERVATIONS':r'односрочн\w*',
              'INTERPOLATION':r'интерпол\w*',
              'EXTRAPOLATION':r'экстрапол\w*',
              'RECALCULATION':r'пересчит\w*|перерасч[её]т\w*|уточнен\w*',
              'LOWER_ACCURACY':r'понижен\w*\s+точност\w*|приближен\w*|сомнительн\w*',
              'MISSING_OR_SPARSE_MEASUREMENTS':r'отсутств\w*|недостаточ\w*|редк\w*',
              'REGULATION_OR_CHANNEL_CHANGE':r'нарушен\w*|деформац\w*'}
    normalized=re.sub(r'(?<=\w)-\s*\n\s*(?=\w)','',text)
    normalized=' '.join(normalized.split())
    result=[]
    for kind,pattern in patterns.items():
        hits=[m[0] for m in re.finditer(pattern,normalized,re.I)]
        if hits: result.append({'kind':kind,'source_terms':hits,'interpretation':'LEXICAL_SOURCE_SIGNAL_READ_FULL_NOTE_INCLUDING_NEGATION',
                                'source_period_and_method_statement':text,'period_start':None,'period_end':None})
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);args=ap.parse_args()
    out=args.output.resolve();assert out.is_relative_to(ROOT);assert not out.exists()
    ledgerpath=BASE/'daily-footnote-supplement-v1/page-resolution-ledger.json'
    ledger=[x for x in read(ledgerpath) if x['status']=='RECOVERED_SOURCE_GRID']
    receiptpath=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json'
    starts=read(BASE/'ordinal-marker-qualification-v1/section-notes-context.json')
    sections=[];notes=[];links=[];editions=[]
    for source in read(receiptpath)['records']:
        targets=[x for x in ledger if x['source_sha256']==source['sha256']]
        if not targets:continue
        assert sha(ROOT/source['raw_path'])==source['sha256']
        with pymupdf.open(ROOT/source['raw_path']) as doc:
            for start in [x for x in starts if x['source_sha256']==source['sha256']]:
                table=re.search(r'Пояснения\s+к\s+таблице\s+(1\.[23])',start['native_page_text'],re.I)[1]
                parameter={'1.2':'water_level','1.3':'discharge'}[table]
                next_title={'1.2':'Расход воды','1.3':'Температура воды'}[table]
                pages=[];combined='';ended=False
                for index in range(start['source_page']-1,min(len(doc),start['source_page']+8)):
                    raw=doc[index].get_text()
                    if index>=start['source_page'] and next_title in ' '.join(raw[:150].split()):ended=True;break
                    offset=len(combined);combined+=raw+'\n'
                    pages.append({'source_page':index+1,'native_text':raw,'native_text_sha256':tsha(raw),'start':offset,'end':offset+len(raw)})
                assert ended,(source['year'],table,'section end unproven')
                section_id=tsha(source['sha256']+table+str(start['source_page']))
                sections.append({'section_id':section_id,'source_sha256':source['sha256'],'source_url':source['url'],'source_year':source['year'],
                                 'table':table,'parameter':parameter,'pages':pages,'next_section_page':index+1,'next_section_title':next_title})
                for begin,end,raw in split_notes(combined):
                    note_id=tsha(section_id+str(begin)+raw)
                    matched=[t for t in targets if t['parameter']==parameter and bind_note(raw,t['identity_proof'],t['year'])]
                    fragments=[]
                    for p in pages:
                        lo=max(begin,p['start']);hi=min(end,p['end'])
                        if lo<hi:
                            frag=p['native_text'][lo-p['start']:hi-p['start']]
                            fragments.append({'source_page':p['source_page'],'native_page_text_sha256':p['native_text_sha256'],
                                              'start':lo-p['start'],'end':hi-p['start'],'raw_text':frag,'raw_text_sha256':tsha(frag)})
                    notes.append({'note_id':note_id,'section_id':section_id,'source_sha256':source['sha256'],'source_year':source['year'],
                                  'parameter':parameter,'raw_text':raw,'raw_text_sha256':tsha(raw),'source_fragments':fragments,
                                  'status':'EXACT_SAME_BOOK_ORDINAL_AND_LABEL' if matched else 'UNBOUND_GENERAL_OTHER_STATION_OR_AMBIGUOUS',
                                  'qualifier_signals':qualifiers(raw) if matched else [],'matched_source_pages':[t['page'] for t in matched]})
                    for t in matched:
                        links.append({'note_id':note_id,'source_sha256':source['sha256'],'source_year':t['year'],'source_page':t['page'],
                                      'station_code':t['station_code'],'parameter':parameter,'registry_ordinal':t['identity_proof']['ordinal'],
                                      'station_label':t['identity_proof']['station_label'],'same_book_identity_proof':t['identity_proof'],
                                      'period_start':None,'period_end':None,'scope':'STATION_PARAMETER_NOTE_NOT_UNIVERSAL_DAILY_FLAG','dwh_eligible':False})
        editions.append({'source_year':source['year'],'source_sha256':source['sha256'],'recovered_pages':len(targets)})
    coverage=[]
    for t in ledger:
        ids=[l['note_id'] for l in links if (l['source_sha256'],l['source_page'],l['parameter'])==(t['source_sha256'],t['page'],t['parameter'])]
        coverage.append({'source_sha256':t['source_sha256'],'source_year':t['year'],'source_page':t['page'],'station_code':t['station_code'],
                         'parameter':t['parameter'],'cells':t['cells'],'note_ids':ids,'status':'EXACT_NOTE_LINKED' if ids else 'SPECIFIC_NOTE_UNRESOLVED_NO_QUALITY_INFERENCE'})
    out.mkdir(parents=True)
    for name,data in [('source-sections.json',sections),('note-index.json',notes),('station-note-links.json',links),('coverage.json',coverage),('editions.json',editions)]:
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    manifest={'status':'IMMUTABLE_SOURCE_QUALIFICATION_NO_DWH_WRITE','source_ledger':{'path':ledgerpath.relative_to(ROOT).as_posix(),'sha256':sha(ledgerpath)},
              'source_receipt':{'path':receiptpath.relative_to(ROOT).as_posix(),'sha256':sha(receiptpath)},'editions':len(editions),'sections':len(sections),'notes':len(notes),
              'linked_notes':sum(bool(n['matched_source_pages']) for n in notes),'page_status_counts':dict(collections.Counter(c['status'] for c in coverage)),
              'cells_by_status':dict(sum((collections.Counter({c['status']:c['cells']}) for c in coverage),collections.Counter())),
              'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)} for p in sorted(out.iterdir())],
              'limitations':['Exact ordinal AND same-book full label required; punctuation/whitespace only normalization, no fuzzy identity.',
                             'Unbound general/grouped/ambiguous notes retained with no automatic station assignment.',
                             'Qualifiers are lexical source signals with full raw statement and may include negation; no universal daily quality or parsed date interval.',
                             'Published raw periods retained; publication year not silently attached to partial dates.','No suitability claim for hydropotential without full note/period review.']}
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in manifest.items() if k not in ('artifacts','limitations')},ensure_ascii=True))

if __name__=='__main__':main()
