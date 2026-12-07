"""Local source-format supplement; shared published parsers remain unchanged."""
import re,calendar
from .kazhydromet_annual_daily import grouped_lines
from .annual_shore_temperature import extract_page,section_year
from .annual_water_temperature import temperature_cell
VERSION='shore-registry-native-supplement-v2'
def recover_registry(doc,year,sha):
    found={};conflicts=[];previous=None;anchor=None
    for index,page in enumerate(doc):
        text=page.get_text();entries=list(re.finditer(r'^\s*[ОOо0](\d{1,2})\s*\.\s+([^\n]+)',text,re.M))
        header=bool(re.search(r'Таблица\s*2\.1\b',text[:250],re.I))
        continuation=previous==index-1 and entries and 'Код' in text[:150] and 'поста' in text[:150]
        if not entries or not(header or continuation):previous=None;continue
        if header:
            years=set(re.findall(r'\b(?:19|20)\d{2}\b',text[:entries[0].start()]));anchor=index+1
            if years!={str(year)}:
                conflicts.append({'source_page':index+1,'printed_years':sorted(years),'publication_year':year,'reason':'REGISTRY_PRINTED_YEAR_CONFLICT','native_text':text});previous=None;continue
        previous=index
        for pos,entry in enumerate(entries):
            block=text[entry.end():entries[pos+1].start()if pos+1<len(entries)else len(text)]
            pairs=list(re.finditer(r'(?<!\d)(\d{8,9})\s+(\d{5})(?!\d)',block))
            if len(pairs)!=1:raise ValueError('Ambiguous registry source code pair')
            pair=pairs[0];ordinal=str(int(entry[1]));label=' '.join((entry[2]+' '+block[:pair.start()]).split())
            if ordinal in found:raise ValueError('Duplicate source ordinal')
            found[ordinal]={'ordinal':ordinal,'station_code':pair[2],'station_label':label,'waterbody_source_code':pair[1],'source_page':index+1,'source_table':'2.1','source_year':year,'source_sha256':sha,'continuation_of_source_page':anchor if not header else None,'native_registry_entry':entry[0]+block}
    return found,conflicts
class SourceGridPage:
    """Only table-number/typographical adapter for the existing geometry kernel."""
    def __init__(self,page):
        self.page=page;self.rect=page.rect;self.invalid=[];self.words=page.get_text('words');lines=grouped_lines(self.words)
        replacements={}
        for _,ws in lines:
            label=' '.join(w[4]for w in ws)
            if re.match(r'^(10|11)\.\s+(?:оз\.|вдхр)',label,re.I):replacements[tuple(ws[0])]='0'+ws[0][4]
        self.words=[tuple(list(w[:4])+[replacements.get(tuple(w),w[4]).replace('oз.','оз.')]+list(w[5:]))for w in self.words]
        yearmatch=re.findall(r'\b(?:19|20)\d{2}\b',page.get_text()[:200])
        if len(set(yearmatch))!=1:return
        year=int(yearmatch[0]);header=None
        for y,ws in lines:
            ns=[w for w in ws if w[4].isdigit()]
            if [w[4]for w in ns]==list(map(str,range(1,13))):header=(y,ns);break
        if header is None:return
        centers=[(w[0]+w[2])/2 for w in header[1]];bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2];excluded=set()
        for y,ws in lines:
            left=' '.join(w[4]for w in ws if w[2]<bounds[0]).strip()
            if left not in ['29','30','31']:continue
            for month in range(1,13):
                if int(left)<=calendar.monthrange(year,month)[1]:continue
                indexes=[i for i,w in enumerate(self.words)if abs(w[1]-y)<=2 and bounds[month-1]<=(w[0]+w[2])/2<bounds[month]]
                if not indexes:continue
                raw=' '.join(self.words[i][4]for i in sorted(indexes,key=lambda i:self.words[i][0]));excluded.update(indexes)
                cell=temperature_cell(raw)
                self.invalid.append({'period_start':None,'period_end':None,'source_year':year,'source_month':month,'source_day':int(left),'temporal_grain':'SOURCE_INVALID_CALENDAR_SLOT','statistic':'SOURCE_REPORTED_MARK','cell_bbox':[bounds[month-1],y-2,bounds[month],y+10],'calendar_review_reason':'INVALID_CALENDAR_SLOT_SOURCE_PLACEHOLDER'if cell['value']is None else'INVALID_CALENDAR_SLOT_VALUE_REVIEW',**cell})
        self.words=[w for i,w in enumerate(self.words)if i not in excluded]
    def get_text(self,kind=None):
        if kind=='words':
            return self.words
        return re.sub(r'(Таблица\s+)1\.7\b',r'\g<1>2.6',self.page.get_text(),count=1,flags=re.I)
def extract_source_only(page,year,family):
    proxy=SourceGridPage(page);registry={};labels={}
    for _,words in grouped_lines(proxy.get_text('words')):
        label=' '.join(w[4]for w in words)
        match=re.match(r"^[ОOо0](\d{1,2})\s*['′ΙIІ]?\s*\.\s+(.+)",label)
        if match and re.search(r'\b(?:оз\.|вдхр)',label,re.I):
            clean,_=section_year(match[2],year);key=str(int(match[1]));labels[key]=label
            registry[key]={'ordinal':key,'station_code':None,'station_label':clean,'source_year':year,'source_table':'NATIVE_TEMPERATURE_HEADER_NOT_REGISTRY'}
    blocks,bad=extract_page(proxy,year,registry,table_family_proof=family)
    if proxy.invalid:
        if len(blocks)!=1:raise ValueError('Invalid calendar mark attribution ambiguous')
        blocks[0]['records'].extend(proxy.invalid)
    actual=re.search(r'Таблица\s+(\d\.\d+)\b',page.get_text()[:300],re.I)[1]
    for block in blocks:
        ordinal=block['identity_proof']['registry']['ordinal'];block['source_ordinal']=ordinal;block['printed_table']=actual
        block['identity_proof']={'basis':'SOURCE_HEADER_ONLY_NO_PROVIDER_IDENTITY','source_ordinal':ordinal,'source_header':labels[ordinal],'provider_station_code':None,'canonical_entity_id':None}
        block['source_quality_flags']=['TABLE_NUMBER_CONFLICT_WITH_SHORE_SECTION']if actual!='2.6'else[]
        native_labels=[' '.join(w[4]for w in ws)for _,ws in grouped_lines(page.get_text('words'))if re.match(r"^[ОOо0]?\d{1,2}\s*['′ΙIІ]?\s*\.",' '.join(w[4]for w in ws))and re.search(r'\b(?:[оo]з\.|вдхр)',' '.join(w[4]for w in ws),re.I)]
        if len(native_labels)==1:
            block['parser_section_label']=block['source_section_label'];block['source_section_label']=native_labels[0];block['identity_proof']['source_header']=native_labels[0]
    return blocks,bad
