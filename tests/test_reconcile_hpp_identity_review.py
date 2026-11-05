import hashlib,json
import pytest
from shapely.geometry import mapping,box
from scripts.reconcile_hpp_identity_review import reconcile_scope


def fixture(tmp_path):
    raw=tmp_path/'source.html';raw.write_text('<p>Project 18.5 MW. Station 44°53\'42.02"N 78°49\'7.59"E</p>',encoding='utf-8')
    sha=hashlib.sha256(raw.read_bytes()).hexdigest()
    source={'source_id':'s','local_path':'source.html','sha256':sha,'url':'https://example.org/source'}
    boundary=tmp_path/'boundary.json';boundary.write_text(json.dumps(mapping(box(70,40,90,50))))
    scope={'boundary':{'sha256':hashlib.sha256(boundary.read_bytes()).hexdigest()},'canonical_members':[{'entity_id':'old','entity_type':'hydropower_plant'}], 'exclusions':{'canonical_entities':[]}}
    coords={'latitude':44+53/60+42.02/3600,'longitude':78+49/60+7.59/3600}
    conflict={'original_entity_id':'old','new_project_entity_id':'new','status':'COORDINATE_PROJECT_IDENTITY_CONFLICT','offending_coordinate':coords,
              'coordinate_quote':'Station 44°53\'42.02"N 78°49\'7.59"E','project_proof':{'sha256':sha,'url':source['url'],'locator':'page1'},'coordinate_source_sha256':sha}
    conflicts={'schema_version':'reviewed-hpp-identity-conflicts/v1','conflicts':[conflict]}
    entities={'entities':[{'entity_id':'new','canonical_name':'Planned project','facility_scope':'INDIVIDUAL_PLANT','proofs':[{**source,'quote':'Project 18.5 MW.'}],
                          'scope_evidence':[{'planned_operation_year':2027,**coords}]}]}
    facts={'sources':[source],'facts':[{'entity_id':'new','source_id':'s','metric':'installed_capacity_mw','value_numeric':18.5,'temporal_basis':'DESIGN_PARAMETER','metadata':{'quoted_value_locator':'Project 18.5 MW.'}}]}
    return scope,conflicts,entities,facts,boundary


def test_reconciliation_idempotent_preserves_original_and_boundary(tmp_path):
    args=fixture(tmp_path);before=json.dumps(args[0],sort_keys=True)
    result=reconcile_scope(*args,root=tmp_path)
    assert json.dumps(args[0],sort_keys=True)==before
    assert result['canonical_member_counts']=={'hydropower_plant':1}
    assert result['canonical_members'][0]['lifecycle_status']=='PLANNED_AS_REPORTED_2024'
    assert result['exclusions']['canonical_entities'][0]['entity_id']=='old'
    assert result['boundary']==args[0]['boundary']
    assert reconcile_scope(result,*args[1:],root=tmp_path)==result


@pytest.mark.parametrize('mutation',['hash','quote','outside','observed','coordinate'])
def test_bad_proofs_refuse_publication(tmp_path,mutation):
    args=fixture(tmp_path)
    if mutation=='hash':args[3]['sources'][0]['sha256']='0'*64
    if mutation=='quote':args[3]['facts'][0]['metadata']['quoted_value_locator']='invented'
    if mutation=='outside':
        args[4].write_text(json.dumps(mapping(box(0,0,1,1))))
        args[0]['boundary']['sha256']=hashlib.sha256(args[4].read_bytes()).hexdigest()
    if mutation=='observed':args[3]['facts'][0]['temporal_basis']='OBSERVED_REPORT'
    if mutation=='coordinate':args[1]['conflicts'][0]['offending_coordinate']['latitude']=45
    with pytest.raises(ValueError):reconcile_scope(*args,root=tmp_path)
