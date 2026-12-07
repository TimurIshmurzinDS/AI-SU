"""Preserve impossible matrix slots separately; never synthesize calendar observations."""
import calendar,re
from .kazhydromet_annual_daily import grouped_lines,extract_page
VERSION='annual-invalid-calendar-missing-placeholder-v1'
def is_placeholder(raw):return raw.strip() in {'-','–','—'}

def invalid_slots(page,year):
    words=page.get_text('words');lines=grouped_lines(words)
    hs=[(y,[w for w in ws if re.fullmatch(r'\d+',w[4])])for y,ws in lines if [w[4]for w in ws if re.fullmatch(r'\d+',w[4])]==list(map(str,range(1,13)))]
    if len(hs)!=1:raise ValueError('AMBIGUOUS_MONTH_HEADER')
    hy,columns=hs[0];centers=[(w[0]+w[2])/2 for w in columns]
    if min(b-a for a,b in zip(centers,centers[1:]))<10:raise ValueError('AMBIGUOUS_MONTH_COLUMNS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    anchors=[]
    for y,ws in lines:
        if y<=hy:continue
        found=[w for w in ws if w[2]<bounds[0] and re.fullmatch(r'\d{1,2}',w[4])]
        if found and int(found[0][4])==len(anchors)+1:
            anchors.append(y)
            if len(anchors)==31:break
    if len(anchors)!=31 or min(b-a for a,b in zip(anchors,anchors[1:]))<4:raise ValueError('AMBIGUOUS_DAY_AXIS')
    tolerance=min(3,min(b-a for a,b in zip(anchors,anchors[1:]))*.3);slots=[]
    for day,y in enumerate(anchors,1):
        for month in range(1,13):
            if day<=calendar.monthrange(year,month)[1]:continue
            cell=sorted([w for w in words if abs(w[1]-y)<=tolerance and bounds[month-1]<=(w[0]+w[2])/2<bounds[month]],key=lambda w:w[0])
            raw=' '.join(w[4]for w in cell)
            slots.append({'date':None,'source_year':year,'matrix_day':day,'matrix_month':month,'raw_value':raw,'native_words':[list(w)for w in cell],
                          'cell_bbox':[bounds[month-1],y-tolerance,bounds[month],y+10],'status':'INVALID_CALENDAR_MISSING_PLACEHOLDER'if is_placeholder(raw)else'INVALID_CALENDAR_BLANK'if not raw else'INVALID_CALENDAR_NON_MISSING_REQUIRES_REVIEW'})
    return slots

def extract_exact_header(page,year,registry,marker_definition=None):
    slots=invalid_slots(page,year)
    if any(s['status']=='INVALID_CALENDAR_NON_MISSING_REQUIRES_REVIEW'for s in slots):raise ValueError('INVALID_CALENDAR_NON_MISSING_REQUIRES_REVIEW')
    discarded=[tuple(w)for s in slots if s['status']=='INVALID_CALENDAR_MISSING_PLACEHOLDER'for w in s['native_words']]
    if not discarded:raise ValueError('NO_INVALID_MISSING_PLACEHOLDERS')
    original=page.get_text('words');clean=[w for w in original if w not in discarded]
    if len(original)-len(clean)!=len(discarded):raise ValueError('NONUNIQUE_INVALID_SLOT_WORD')
    class CalendarView:
        def get_text(self,kind=None):return clean if kind=='words'else page.get_text()
    result=extract_page(CalendarView(),year,ordinal_registry=registry)
    result['station_identity_proof']=result['station_identity_proof'] or {'station_code':result['station_code'],'source_year':year,'identity_basis':'EXPLICIT_SOURCE_PROVIDER_CODE_UNMODIFIED'}
    result['station_identity_proof']=result['station_identity_proof']|{'invalid_calendar_slots':slots,'valid_calendar_cells_modified':False}
    return result
