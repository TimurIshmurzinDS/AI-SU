"""Raised post-dot digit / Greek-I marker identity, with unmodified source grids."""
import re
from .kazhydromet_annual_daily import grouped_lines,normalized_label,extract_page
VERSION='annual-raised-marker-variants-v1'

def marker_proofs(native,registry):
    found=[]
    for block in native['blocks']:
        for line in block.get('lines',[]):
            spans=[s for s in line['spans'] if s['text'].strip()]
            if len(spans)<3:continue
            main,mark,tail=spans[:3];m=re.fullmatch(r'(\d{1,3})(\.?)',main['text'].strip())
            if not m or mark['text'].strip() not in {'1','I','Ι'}:continue
            label=''.join(s['text'] for s in spans[2:]).strip()
            if not m[2]:
                if mark['text'].strip()!='Ι' or not label.startswith('.'):continue
                label=label[1:]
            proof=registry.get(m[1])
            if not proof or normalized_label(label)!=normalized_label(proof['station_label']):continue
            size=main['size']
            if not (mark['flags']&1 and mark['size']<=size*.8 and main['origin'][1]-mark['origin'][1]>=size*.2):continue
            if abs(tail['origin'][1]-main['origin'][1])>size*.15:continue
            # Published spacing may include a blank; marker stays within two main-character widths.
            if not (-.5<=mark['bbox'][0]-main['bbox'][2]<=size*2 and -.5<=tail['bbox'][0]-mark['bbox'][2]<=size*2):continue
            found.append({'ordinal':m[1],'marker_raw':mark['text'].strip(),'marker_codepoint':f"U+{ord(mark['text'].strip()):04X}",
                          'native_spans':spans,'native_line_bbox':list(line['bbox']),'registry':proof,
                          'prefix_raw':main['text'].strip()+mark['text'].strip()+('' if m[2] else '.'),
                          'label_raw':label,'identity_basis':'EXPLICIT_ORDINAL_PLUS_RAISED_MARKER_AND_EXACT_SAME_BOOK_LABEL'})
    return found

def extract_exact_header(page,year,registry,marker_definition=None):
    if not marker_definition:raise ValueError('NO_SOURCE_MARKER_LEGEND')
    words=page.get_text('words');lines=grouped_lines(words)
    hs=[y for y,ws in lines if [w[4]for w in ws if re.fullmatch(r'\d+',w[4])]==list(map(str,range(1,13)))]
    if not hs:raise ValueError('NO_EXACT_12_MONTH_HEADER')
    proofs=[p for p in marker_proofs(page.get_text('dict'),registry)if p['native_line_bbox'][1]<hs[0]]
    if len(proofs)!=1:raise ValueError('NO_UNIQUE_RAISED_MARKER_EXACT_LABEL_PROOF')
    proof=proofs[0]
    if proof['registry']['source_year']!=year:raise ValueError('REGISTRY_YEAR_MISMATCH')
    native_text=''.join(s['text'] for s in proof['native_spans'])
    matching=[ws for y,ws in lines if y<hs[0] and normalized_label(' '.join(w[4] for w in ws))==normalized_label(native_text)]
    if len(matching)!=1:raise ValueError('MARKER_NATIVE_WORD_LINE_AMBIGUOUS')
    ws=matching[0];prefix=proof['prefix_raw'];n=next((n for n in (1,2,3)if ''.join(w[4] for w in ws[:n])==prefix),None)
    if n is None:raise ValueError('EXACT_IDENTITY_TOKEN_PREFIX_MISSING')
    selected=ws[:n];adapted=[]
    for w in words:
        if w==selected[0]:adapted.append(tuple(list(w[:4])+[proof['registry']['station_code']+'.']+list(w[5:])))
        elif w not in selected[1:]:adapted.append(w)
    class IdentityView:
        def get_text(self,kind=None):return adapted if kind=='words'else page.get_text()
    result=extract_page(IdentityView(),year,ordinal_registry=registry)
    assert result['station_code']==proof['registry']['station_code']
    result['header_text']='\n'.join(' '.join(w[4]for w in ws)for y,ws in lines if y<hs[0])
    result['station_identity_proof']=dict(proof['registry'])|{'raised_marker_proof':proof,'marker_definition':marker_definition}
    return result
