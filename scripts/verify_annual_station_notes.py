"""Independent source-fragment and word/numeric-token identity readback."""
import collections,hashlib,json,re
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'output/cleaning-20261119/annual'
def read(p):return json.loads(p.read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def th(s):return hashlib.sha256(s.encode()).hexdigest()
def main():
    folder=BASE/'station-note-index-v1';m=read(folder/'manifest.json');notes=read(folder/'note-index.json');sections=read(folder/'source-sections.json');links=read(folder/'station-note-links.json');cov=read(folder/'coverage.json')
    for a in m['artifacts']:assert sha(ROOT/a['path'])==a['sha256']
    src={r['sha256']:r for r in read(ROOT/m['source_receipt']['path'])['records']};texts={}
    for s in sections:
        r=src[s['source_sha256']];assert sha(ROOT/r['raw_path'])==r['sha256']
        with pymupdf.open(ROOT/r['raw_path']) as doc:
            for p in s['pages']:
                actual=doc[p['source_page']-1].get_text();assert actual==p['native_text'] and th(actual)==p['native_text_sha256'];texts[(r['sha256'],p['source_page'])]=actual
    for n in notes:
        assert th(n['raw_text'])==n['raw_text_sha256']
        for f in n['source_fragments']:
            actual=texts[(n['source_sha256'],f['source_page'])];assert th(actual)==f['native_page_text_sha256'];assert actual[f['start']:f['end']]==f['raw_text'];assert th(f['raw_text'])==f['raw_text_sha256']
    byid={n['note_id']:n for n in notes};assert len(byid)==len(notes)
    for l in links:
        n=byid[l['note_id']];proof=l['same_book_identity_proof'];assert proof['source_sha256']==l['source_sha256']==n['source_sha256'];assert str(proof['station_code'])==l['station_code'];assert n['parameter']==l['parameter']
        match=re.match(r'\s*(\d+)\.\s*(.*)',n['raw_text'],re.S);assert match and match[1]==str(proof['ordinal'])
        # Source '1км' and registry '1 км': tokenize numbers separately, preserving all letters.
        tokens=re.findall(r'\d+|[^\W\d_]+',match[2].casefold());wanted=re.findall(r'\d+|[^\W\d_]+',proof['station_label'].casefold());assert tokens[:len(wanted)]==wanted
    assert len(cov)==237 and sum(c['cells'] for c in cov)==86565
    assert len({s['source_year'] for s in sections})==11
    out={'status':'PASS','manifest_sha256':sha(folder/'manifest.json'),'verified_native_pages':len(texts),'verified_note_blocks':len(notes),'verified_exact_identity_links':len(links),'coverage':m['page_status_counts'],'cells':m['cells_by_status'],'source_qualifier_signal_counts':dict(collections.Counter(q['kind'] for n in notes for q in n['qualifier_signals'])),'visual_review':[{'path':(BASE/f'review/notes-{y}-p{p}.png').relative_to(ROOT).as_posix(),'sha256':sha(BASE/f'review/notes-{y}-p{p}.png'),'finding':'Printed ordinal/label inconsistency preserved; no shifted-ordinal inference.'}for y,p in [(2006,130),(2010,143)]],'limits':['All native text/fragment hashes read back; only two rendered pages visually reviewed in this pass.','Partial periods remain raw; lexical method signals require full note interpretation.','No DWH writes.']}
    path=BASE/'station-note-index-v1-verification.json';assert not path.exists();path.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(out,ensure_ascii=True))
if __name__=='__main__':main()
