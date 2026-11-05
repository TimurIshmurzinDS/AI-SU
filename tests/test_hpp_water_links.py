import json

from sqlalchemy import create_engine, text

from backend.analytics.assessment_evidence import _Reader
from backend.analytics.hpp_water_links import append_hpp_water_links
from scripts.link_hpp_water_evidence import DDL


def test_exact_endpoints_public_provenance_and_optional_table():
    db = create_engine('sqlite://')
    reader = _Reader(db)
    empty = {'relations': [], 'sources': []}
    append_hpp_water_links(reader, empty, 'hpp')
    assert empty['relations'] == [] and reader.unavailable == []
    with db.begin() as c:
        c.execute(text(DDL))
        c.execute(text('INSERT INTO reviewed_hpp_water_link VALUES (:a,:b,:c,:d,:e,:f,:g,:h,:i)'),
                  dict(a='link', b='hpp', c='water', d='DOCUMENTED_DOWNSTREAM_CONNECTION',
                       e='source', f='https://example.org/primary', g='a'*64, h='paragraph 1',
                       i=json.dumps({'quote':'Plant on tributary', 'archive_path':'C:/private',
                                     'evidence_chain':[{'source_id':'chain','source_url':'https://example.org/chain',
                                     'source_sha256':'b'*64,'source_locator':'paragraph 2','quote':'Tributary to river',
                                     'local_path':'private'}]})))
    for endpoint in ['hpp', 'water']:
        result = {'relations': [], 'sources': []}
        append_hpp_water_links(_Reader(db), result, endpoint)
        append_hpp_water_links(_Reader(db), result, endpoint)
        assert len(result['relations']) == 1
        relation = result['relations'][0]
        assert relation['predicate'] == 'DOCUMENTED_DOWNSTREAM_CONNECTION'
        assert relation['quantitative_flow_inference_allowed'] is False
        assert {s['source_id'] for s in result['sources']} == {'source', 'chain'}
        assert 'private' not in json.dumps(result)
    unrelated = {'relations': [], 'sources': []}
    append_hpp_water_links(_Reader(db), unrelated, 'other')
    assert unrelated['relations'] == []


def test_bounded_links_report_reader_truncation():
    class Reader:
        def rows(self, section, sql, params, **kwargs):
            assert section == 'reviewed_hpp_water_links'
            assert params == {'id':'hpp','limit':201}
            assert 'LIMIT :limit' in sql and kwargs['optional'] is True
            return []
    append_hpp_water_links(Reader(), {'relations':[], 'sources':[]}, 'hpp')
