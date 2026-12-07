"""Annual nominal-slot ice/snow source cells; no guessed event dates."""
import re
from .kazhydromet_annual_daily import grouped_lines,parse_cell,normalized_label
from .annual_water_temperature import resolve_identity
VERSION='annual-ice-snow-native-v4'
MONTHS=[9,10,11,12,1,2,3,4,5,6]

def ice_cell(raw,parameter):
    result=parse_cell(raw)
    if result['value'] is not None and result['value']<0:result['status']='REVIEW_NEGATIVE_THICKNESS'
    if parameter=='snow_depth_on_ice' and result['value']==0:result['interpretation']='SOURCE_REPORTED_ZERO_NOT_PROOF_OF_NO_SNOW'
    return result

def identity(label,year,table,river_registry,lake_registry):
    if table in ['1.8','1.13']:return resolve_identity(label,year,river_registry)
    match=re.fullmatch(r"[ОOо0](\d{1,2})[IΙІ'′]?\s*\.\s+(.+)",label)
    if not match:raise ValueError('LAKE_ORDINAL_HEADER_MISSING')
    proof=lake_registry.get(str(int(match[1])))
    if not proof or proof['source_year']!=year:raise ValueError('LAKE_SAME_BOOK_REGISTRY_MISSING')
    text=match[2];explicit=re.match(r'(\d{5})\.\s+(.+)',text)
    if explicit:
        if explicit[1]!=proof['station_code']:raise ValueError('LAKE_PROVIDER_CODE_CONFLICT')
        text=explicit[2]
    # Source measurement-section qualifier is retained separately, never an identity alias.
    base=re.sub(r'\s*\((?:у берега|на удаленном участке[^)]*)\)\s*$','',text,flags=re.I)
    if normalized_label(base)!=normalized_label(proof['station_label']):raise ValueError('LAKE_EXACT_LABEL_MISMATCH')
    return proof['station_code'],{'basis':'SAME_PDF_LAKE_ORDINAL_EXACT_LABEL','registry':proof,'original_section_label':label}

def extract_page(page,year,river_registry,lake_registry):
    text=page.get_text();words=page.get_text('words');lines=grouped_lines(words)
    heading=re.search(r'таблица\s+(1\.8|1\.13|2\.11|2\.9)\b',text[:300],re.I)
    if not heading or not re.search(r'толщина\s+льда',text[:300],re.I):raise ValueError('NOT_ICE_SNOW_TABLE')
    table=heading[1]
    if not re.search(r'\bсм\b',text[:350],re.I):raise ValueError('CM_UNIT_UNCONFIRMED')
    if not re.search(r'\b'+str(year)+r'\b',text):raise ValueError('PRINTED_PUBLICATION_YEAR_UNCONFIRMED')
    monthrow=None;subrow=None
    for y,ws in lines:
        nums=[w for w in ws if w[4].isdigit()]
        if [w[4] for w in nums] in [list(map(str,MONTHS)),list(map(str,MONTHS[:8]))]:monthrow=(y,nums)
        subs=[w for w in ws if w[4].casefold() in ['лед','лёд','снег']]
        if [w[4].casefold().replace('ё','е') for w in subs] in [['лед','снег']*n for n in [8,10]]+[['снег','лед']*n for n in [8,10]]:subrow=(y,subs)
    if not monthrow or not subrow:raise ValueError('EXACT_MONTH_AND_ICE_SNOW_AXES_MISSING')
    months=[int(w[4])for w in monthrow[1]]
    if len(subrow[1])!=2*len(months):raise ValueError('MONTH_PARAMETER_COLUMN_COUNT_CONFLICT')
    centers=[(w[0]+w[2])/2 for w in subrow[1]]
    if min(b-a for a,b in zip(centers,centers[1:]))<3:raise ValueError('AMBIGUOUS_PARAMETER_COLUMNS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    labels=[]
    for y,ws in lines:
        label=' '.join(w[4] for w in ws)
        if re.match(r"^(?:[ОOо0]?\d{1,3})['′ΙIІ]?\s*\.",label) and re.search(r'\b(?:р\.|руч|кан|оз\.|вдхр)',label,re.I):labels.append((y,label))
    if not labels:raise ValueError('STATION_LABELS_MISSING')
    blocks=[];bad=[]
    for pos,(sy,label) in enumerate(labels):
        ey=labels[pos+1][0] if pos+1<len(labels) else page.rect.height
        native='\n'.join(' '.join(w[4] for w in ws)for y,ws in lines if sy<=y<ey)
        try:
            code,proof=identity(label,year,table,river_registry,lake_registry)
            anchors=[];last=[]
            for y,ws in lines:
                if not sy<y<ey:continue
                left=' '.join(w[4] for w in ws if w[2]<bounds[0]).casefold().strip()
                if left in ['5','10','15','20','25']:anchors.append((y,left))
                elif re.fullmatch(r'(?:последний|посл\.?)(?: день)?|день',left):last.append(y)
            if [a[1]for a in anchors]!=['5','10','15','20','25'] or not last:raise ValueError('EXACT_SIX_NOMINAL_SLOTS_MISSING')
            anchors.append((sum(last)/len(last),'LAST_DAY'))
            if any(b[0]-a[0]<4 for a,b in zip(anchors,anchors[1:])):raise ValueError('AMBIGUOUS_SLOT_ROWS')
            records=[]
            for index,(y,slot) in enumerate(anchors):
                lo=(anchors[index-1][0]+y)/2 if index else y-3
                hi=(y+anchors[index+1][0])/2 if index<5 else max(last)+5
                for col in range(len(centers)):
                    cell=sorted([w for w in words if lo<=w[1]<hi and bounds[col]<=(w[0]+w[2])/2<bounds[col+1]],key=lambda w:(w[1],w[0]))
                    raw=' '.join(w[4]for w in cell);parameter='ice_thickness'if subrow[1][col][4].casefold().replace('ё','е')=='лед' else'snow_depth_on_ice'
                    records.append({'parameter':parameter,'unit':'cm','source_month':months[col//2],'source_nominal_day':slot,'observation_date':None,'temporal_grain':'SOURCE_NOMINAL_FIVE_DAY_SLOT','calendar_year_assignment':'UNRESOLVED_SEASON_MONTH_YEAR','cell_bbox':[bounds[col],lo,bounds[col+1],hi],**ice_cell(raw,parameter)})
            blocks.append({'station_code':code,'identity_proof':proof,'source_table':table,'source_section_label':label,'native_block_text':native,'records':records})
        except ValueError as exc:bad.append({'reason':str(exc),'source_section_label':label,'native_block_text':native})
    return blocks,bad
