"""Strict identity-only adapter; untouched native daily cell coordinates and values."""
import re
from .kazhydromet_annual_daily import grouped_lines,normalized_label,extract_page
VERSION='annual-exact-header-identity-v2'

def identify_header(lines,registry,*,allow_roman_marker):
    found=[]
    for y,words in lines:
        text=' '.join(w[4] for w in words)
        match=re.fullmatch(r'\s*(\d{1,3})(?:\.(I)?|\s*(I)\.)\s+(.+)',text)
        marker=bool(match and (match[2] or match[3]))
        if not match or (marker and not allow_roman_marker):continue
        proof=registry.get(match[1])
        if not proof or normalized_label(match[4])!=normalized_label(proof['station_label']):continue
        # Only ordinal/marker tokens are adapted; no label/grid token is consumed.
        count=1
        if words[0][4]==match[1] and len(words)>1 and words[1][4]=='I.':count=2
        elif words[0][4] not in {match[1]+'.',match[1]+'.I',match[1]+'I.'}:continue
        found.append({'registry':proof,'format':'EXPLICIT_ROMAN_I_MARKER' if marker else 'PLAIN_ORDINAL_EXACT_LABEL',
                      'identity_token_count':count,
                      'native_header_words':[list(w) for w in words],'native_header_text':text,'header_y':y})
    return found[0] if len(found)==1 else None

def extract_exact_header(page,year,registry,marker_definition=None):
    original=page.get_text('words');lines=grouped_lines(original)
    headers=[y for y,ws in lines if [w[4] for w in ws if re.fullmatch(r'\d+',w[4])]==list(map(str,range(1,13)))]
    if not headers:raise ValueError('NO_EXACT_12_MONTH_HEADER')
    hy=headers[0];before=[(y,ws)for y,ws in lines if y<hy]
    if any(re.search(r'\b\d{5}\.',w[4])for _,ws in before for w in ws):raise ValueError('EXPLICIT_CODE_PRESENT_NO_OVERRIDE')
    proof=identify_header(before,registry,allow_roman_marker=bool(marker_definition))
    if not proof:raise ValueError('NO_UNIQUE_EXACT_NATIVE_ORDINAL_LABEL_LINE')
    if proof['registry']['source_year']!=year:raise ValueError('SAME_BOOK_YEAR_MISMATCH')
    target=tuple(proof['native_header_words'][0]);removed=[tuple(w) for w in proof['native_header_words'][1:proof['identity_token_count']]];replacements=0;adapted=[]
    for word in original:
        if word==target:
            new=list(word);new[4]=proof['registry']['station_code']+'.';adapted.append(tuple(new));replacements+=1
        elif word not in removed:adapted.append(word)
    if replacements!=1:raise ValueError('NATIVE_HEADER_TOKEN_NOT_UNIQUE')
    class IdentityView:
        def get_text(self,kind=None):return adapted if kind=='words' else page.get_text()
    result=extract_page(IdentityView(),year,ordinal_registry=registry)
    if result['station_code']!=proof['registry']['station_code']:raise ValueError('IDENTITY_NOT_USED')
    result['header_text']='\n'.join(' '.join(w[4] for w in ws)for _,ws in before)
    result['station_identity_proof']=dict(proof['registry'])|{'header_resolution_proof':proof,'marker_definition':marker_definition if proof['format']=='EXPLICIT_ROMAN_I_MARKER' else None}
    result['station_identity_basis']='SAME_PDF_EXACT_NATIVE_HEADER_ORDINAL_AND_LABEL'
    return result
