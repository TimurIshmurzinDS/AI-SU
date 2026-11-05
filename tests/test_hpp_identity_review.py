import json
from backend.analytics import hpp_identity_review as review


def test_public_old_and_planned_project_warnings(tmp_path,monkeypatch):
    path=tmp_path/'review.json'
    path.write_text(json.dumps({'schema_version':'reviewed-hpp-identity-conflicts/v1','conflicts':[{
        'original_entity_id':'old','new_project_entity_id':'new','original_registry_capacity_mw':26,
        'original_registry_commissioning_year':2025,'coordinate_source_url':'https://example.org/hearing',
        'coordinate_source_sha256':'a'*64,'project_proof':{'url':'https://example.org/screening','sha256':'b'*64,'locator':'page1','local_path':'PRIVATE'},
        'original_coordinate_archive':{'local_path':'PRIVATE'}}]}),encoding='utf-8')
    monkeypatch.setattr(review,'REVIEW_PATH',path)
    for identifier,code in [('old','COORDINATE_PROJECT_IDENTITY_CONFLICT'),('new','PLANNED_PROJECT_NOT_VERIFIED_OPERATIONAL')]:
        result={'gaps':[],'sources':[]}
        review.append_hpp_identity_review(result,identifier)
        review.append_hpp_identity_review(result,identifier)
        assert result['gaps'][0]['code']==code and len(result['gaps'])==1
        assert len(result['sources'])==2
        assert 'PRIVATE' not in json.dumps(result)
    unrelated={'gaps':[],'sources':[]}
    review.append_hpp_identity_review(unrelated,'unrelated')
    assert unrelated=={'gaps':[],'sources':[]}


def test_bounded_review_file_and_missing_optional_manifest(tmp_path,monkeypatch):
    path=tmp_path/'missing.json';monkeypatch.setattr(review,'REVIEW_PATH',path)
    result={'gaps':[],'sources':[]};review.append_hpp_identity_review(result,'old')
    assert result['gaps']==[]
    path.write_bytes(b' '*(review.MAX_BYTES+1))
    review.append_hpp_identity_review(result,'old')
    assert result['gaps'][0]['code']=='HPP_IDENTITY_REVIEW_UNAVAILABLE'
