import json,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_shore_registry_supplement import recover_registry,extract_source_only
def source(year):return next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records']if s['year']==year)
def test_spacing_and_continuation_recover_exact2012_codes():
    s=source(2012)
    with pymupdf.open(ROOT/s['raw_path'])as d:
        reg,conflicts=recover_registry(d,2012,s['sha256'])
        assert len(reg)==11 and reg['1']['station_code']=='14904'and reg['11']['station_code']=='14920'
        assert reg['11']['continuation_of_source_page']==299
        family={'source_table':'2.6','publication_year':2012,'native_header_text':d[319].get_text()[:300]}
        blocks,_=extract_source_only(d[327],2012,family)
        invalid=[r for r in blocks[0]['records']if r['period_start']is None]
        assert len(invalid)==1 and invalid[0]['raw_value']=='-'and invalid[0]['value']is None
        assert invalid[0]['calendar_review_reason']=='INVALID_CALENDAR_SLOT_SOURCE_PLACEHOLDER'
        assert invalid[0]['source_day']==31 and invalid[0]['source_month']==11
        blocks,_=extract_source_only(d[329],2012,family)
        assert blocks and blocks[0]['source_ordinal']=='10'and blocks[0]['source_section_label'].startswith('10.')
def test_2015_registry_year_conflict_and_native_only_table_number():
    s=source(2015)
    with pymupdf.open(ROOT/s['raw_path'])as d:
        reg,conflicts=recover_registry(d,2015,s['sha256']);assert not reg and conflicts
        family={'source_table':'2.6','publication_year':2015,'native_header_text':d[337].get_text()[:300]}
        blocks,bad=extract_source_only(d[340],2015,family)
        assert blocks and blocks[0]['station_code']is None
        assert blocks[0]['printed_table']=='1.7' and blocks[0]['identity_proof']['basis']=='SOURCE_HEADER_ONLY_NO_PROVIDER_IDENTITY'
        assert blocks[0]['records'][0]['period_start'].startswith('2015-')
