import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from src.facts.adapters.annual_measured_discharge import decode_row


def row():
    return ['1','29.02','1','ЛДС','100','0','2','0','1','3','0.5','1','-','В 6/6','а','','','']


def test_spot_values_and_null_not_daily():
    r=decode_row(row(),2024)
    assert r['date']=='2024-02-29' and r['time'] is None
    assert r['temporal_basis']=='SPOT_DISCHARGE_MEASUREMENT'
    assert r['measurements']['discharge']['value']==0
    assert r['measurements']['submerged_frazil_area']['value'] is None
    assert r['measurement_conditions']=='ЛДС'


def test_calendar_and_flags():
    with pytest.raises(ValueError):decode_row(row(),2023)
    c=row();c[5]='1.2*';r=decode_row(c,2024)
    assert r['measurements']['discharge']['flags']=='*'
    c[1]='29.02 12:30';r=decode_row(c,2024)
    assert r['time']=='12:30' and r['timezone']=='UNKNOWN_SOURCE_CLOCK'


def test_no_number_coercion_or_truncated_grid():
    c=row();c[5]='1/2';r=decode_row(c,2024)
    assert r['measurements']['discharge']['value'] is None
    with pytest.raises(ValueError):decode_row(c[:-1],2024)


def test_actual_multistation_page_and_cubic_unit_guard():
    import json,pymupdf
    from src.facts.adapters.annual_measured_discharge import extract_page
    root=Path(__file__).resolve().parents[1]
    receipt=root/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json'
    if not receipt.exists():pytest.skip('Local immutable annual archive fixture unavailable')
    source=next(x for x in json.loads(receipt.read_text(encoding='utf8'))['records'] if x['year']==2024)
    with pymupdf.open(root/source['raw_path']) as doc:
        page=doc[170];result=extract_page(page,2024,{})
        assert len(result['records'])==27 and not result['rejected']
        assert {r['station_code'] for r in result['records']}=={'14002','14004'}
        assert result['records'][0]['measurements']['discharge']['value']==395
        class BadUnitPage:
            rect=page.rect
            def get_text(self,kind=None):
                if kind=='words':return [(*w[:4],w[4].replace('куб.',''),*w[5:]) for w in page.get_text('words')]
                return page.get_text()
        with pytest.raises(ValueError,match='CUBIC_DISCHARGE_UNIT'):
            extract_page(BadUnitPage(),2024,{})


def test_runner_accepts_new_receipt_scope_and_immutable_output():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from scripts.clean_annual_measured_discharge import arguments
    args=arguments(['--source-receipt','new.json','--scope-manifest','scope.json','--output','new-output'])
    assert args.source_receipt==Path('new.json')
    assert args.scope_manifest==Path('scope.json')
    assert args.output==Path('new-output')
