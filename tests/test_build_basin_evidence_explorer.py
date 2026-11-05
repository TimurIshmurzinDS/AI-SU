import json
from scripts.build_basin_evidence_explorer import safe_json,project,path_data,public,member_point


def test_embedded_source_text_cannot_end_script():
    raw=safe_json({'name':'</script><script>alert(1)</script>'})
    assert '</script>' not in raw
    assert json.loads(raw)['name'].startswith('</script>')


def test_projection_and_polygon_holes_preserved():
    assert project(80,45)[0]>project(75,45)[0]
    assert project(75,45)[1]>project(75,46)[1]
    geometry={'type':'Polygon','coordinates':[[[75,45],[76,45],[76,46],[75,45]],[[75.2,45.2],[75.3,45.2],[75.2,45.3],[75.2,45.2]]]}
    assert path_data(geometry).count('Z')==2


def test_public_evidence_drops_local_paths_recursively():
    assert public({'local_path':'C:/secret','nested':[{'archive_path':'private','url':'https://example.org'}]})=={'nested':[{'url':'https://example.org'}]}


def test_identity_conflict_never_uses_wrong_project_coordinate():
    member={'entity_id':'old','evidence':{'longitude':78.8,'latitude':44.9}}
    conflicts=[{'original_entity_id':'old','new_project_entity_id':'new'}]
    assert member_point(member,conflicts) is None
    member['entity_id']='new'
    assert member_point(member,conflicts).x==78.8
