"""Bounded remainder inventory; diagnostic classes are not new identity proofs."""
import collections,hashlib,json,re
import pymupdf
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'output/cleaning-20261119/annual'
def read(p):return json.loads(p.read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    out=BASE/'daily-remaining-triage-v1';assert not out.exists()
    qp=BASE/'v3/quarantine.json';prior=BASE/'daily-footnote-supplement-v1/page-resolution-ledger.json';new=BASE/'daily-header-supplement-v2/page-resolution-ledger.json';rp=BASE/'v3/annual-ordinal-registry.json'
    done={(r['source_sha256'],r['page']) for p in [prior,new] for r in read(p) if r['status']=='RECOVERED_SOURCE_GRID'}
    attempts={(r['source_sha256'],r['page']):r for r in read(new)}
    registries={r['source_sha256']:r['mappings'] for r in read(rp)};rows=[]
    sources={r['sha256']:r for r in read(ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')['records']}
    for q in read(qp):
        key=(q['source_sha256'],q['page'])
        if key in done:continue
        raw=q.get('native_page_text')
        if raw is None:
            source=sources[q['source_sha256']];assert sha(ROOT/source['raw_path'])==source['sha256']
            with pymupdf.open(ROOT/source['raw_path']) as doc:raw=doc[q['page']-1].get_text()
        head=raw[:1200];headers=[line.strip() for line in head.splitlines() if re.match(r'\s*\d{1,4}[^\n]{0,15}(?:р\.|ручей)',line)]
        category='BASELINE_NON_IDENTITY_GATE';example=headers[0] if headers else head[:250]
        if q['reason'].startswith('ORDINAL_'):
            if any('Ι' in h for h in headers):category='GREEK_I_ENCODING_REQUIRES_EXPLICIT_GLYPH_REVIEW'
            elif any(re.match(r'\d+[1I]?\s*[аб]',h) for h in headers):category='MULTIPART_STATION_HEADER_REQUIRES_SEPARATE_FORM_REVIEW'
            elif any(re.match(r'\d+1\.',h) for h in headers):category='RAISED_DIGIT_REJECTED_BY_PRIOR_GEOMETRY_OR_EXACT_LABEL_GATES'
            elif any(re.match(r'\d+\.[1I]',h) for h in headers):category='POST_DOT_DIGIT_OR_MARKER_REQUIRES_NATIVE_GEOMETRY_REVIEW'
            else:category='EXACT_ORDINAL_OR_FULL_LABEL_UNRESOLVED'
        attempted=attempts.get(key)
        if attempted and attempted.get('reason')=='STATION_NOT_IN_REVIEWED_SCOPE_REGISTRY':category='EXACT_SOURCE_IDENTITY_OUTSIDE_REVIEWED_SCOPE_REGISTRY'
        candidates=[]
        for h in headers:
            token=re.match(r'(\d+)',h)[1]
            for ordinal in {token,token[:-1] if token.endswith('1') else token}:
                proof=registries.get(key[0],{}).get(ordinal)
                if proof:candidates.append({'possible_ordinal':ordinal,'registry_label':proof['station_label'],'station_code':proof['station_code'],'registry_page':proof['source_page'],'status':'DIAGNOSTIC_ONLY_NOT_BOUND'})
        rows.append({k:q[k] for k in ['year','page','source_sha256','source_url','reason']}|{'triage_category':category,'native_header_examples':headers,'native_excerpt':example,'native_page_text_sha256':hashlib.sha256(raw.encode()).hexdigest(),'possible_registry_comparisons':candidates,'latest_attempt':attempted,'dwh_eligible':False})
    out.mkdir();(out/'remaining-pages.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
    manifest={'status':'BOUNDED_REMAINDER_TRIAGE_NOT_RECOVERED_DATA','baseline_quarantine_pages':len(read(qp)),'prior_recovered_pages':237,'new_recovered_pages':67,'remaining_pages':len(rows),'remaining_baseline_reasons':dict(collections.Counter(r['reason']for r in rows)),'diagnostic_category_counts':dict(collections.Counter(r['triage_category']for r in rows)),'inputs':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)}for p in [qp,prior,new,rp]],'artifacts':[{'path':(out/'remaining-pages.json').relative_to(ROOT).as_posix(),'sha256':sha(out/'remaining-pages.json')}],'limitations':['Diagnostics identify patterns for later review, not proof allowing changed identity, source year, calendar or scope.','88 initial month-header failures include contents/methodology and are not all missing daily tables.','Old header supplement v1 is superseded by v2; do not add both.','No DWH/KG writes.']}
    assert len(rows)+len(done)==len(read(qp))
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(manifest,ensure_ascii=True))
if __name__=='__main__':main()
