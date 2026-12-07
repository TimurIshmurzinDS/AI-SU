import hashlib
import json

import pytest

from src.scope.hydro_dwh_prune import protected_projection_ids


class Cursor:
    def __init__(self, rows, exists=True):
        self.rows, self.exists = rows, exists
        self.queries = []

    def execute(self, sql, params=None):
        self.queries.append((sql, params))

    def fetchone(self):
        return ("bridge_basin_scope_entity" if self.exists else None,)

    def fetchall(self):
        return self.rows


def proof(tmp_path):
    boundary = tmp_path / "boundary.geojson"
    boundary.write_bytes(b'{"features": []}')
    sha = hashlib.sha256(boundary.read_bytes()).hexdigest()
    publication = tmp_path / "scope.json"
    publication.write_text(json.dumps({"boundary": {"sha256": sha}}), encoding="utf8")
    return boundary, publication, sha


def test_protects_reviewed_china_and_meteo_without_expanding_legacy(tmp_path):
    boundary, publication, sha = proof(tmp_path)
    legacy = {"kz-hpp"}
    cursor = Cursor([
        ("china-hpp", sha, "REVIEWED_SOURCE", {"publication": "proof"}),
        ("meteo", sha, "EXACT_CODE", {"station_id": "123"}),
    ])
    kept = protected_projection_ids(cursor, legacy, boundary=boundary, publication=publication)
    assert kept == {"kz-hpp", "china-hpp", "meteo"}
    assert legacy == {"kz-hpp"}
    assert "other-basin-hpp" not in kept
    assert cursor.queries[-1][1] == ("ili-balkhash-connected-v1",)


@pytest.mark.parametrize("bad", ["boundary", "evidence", "basis"])
def test_invalid_reviewed_scope_aborts_cleanup(tmp_path, bad):
    boundary, publication, sha = proof(tmp_path)
    row = ["china", sha, "REVIEWED", {"source": "proof"}]
    row[{"boundary": 1, "basis": 2, "evidence": 3}[bad]] = "stale" if bad == "boundary" else None
    with pytest.raises(ValueError):
        protected_projection_ids(Cursor([row]), {"kz"}, boundary=boundary, publication=publication)


def test_absent_new_table_keeps_legacy_compatibility():
    assert protected_projection_ids(Cursor([], exists=False), {"kz"}) == {"kz"}


def test_changed_boundary_file_aborts(tmp_path):
    boundary, publication, sha = proof(tmp_path)
    boundary.write_bytes(b'changed')
    with pytest.raises(ValueError):
        protected_projection_ids(Cursor([]), {"kz"}, boundary=boundary, publication=publication)


def test_existing_bridge_without_target_scope_aborts(tmp_path):
    boundary, publication, sha = proof(tmp_path)
    with pytest.raises(ValueError):
        protected_projection_ids(Cursor([]), {"kz"}, boundary=boundary, publication=publication)


def test_new_management_scope_preserved_without_relabelling_legacy(tmp_path):
    boundary,publication,sha=proof(tmp_path)
    new=tmp_path/'management.json'
    new.write_text(json.dumps({'scope_id':'balkhash-alakol-kz-v1','boundary':{'path':str(boundary),'sha256':sha}}))
    class ScopedCursor(Cursor):
        def fetchall(self):
            identifier='alakol' if self.queries[-1][1]==('balkhash-alakol-kz-v1',) else 'old'
            return [(identifier,sha,'EXACT_SOURCE',{'source':'proof'})]
    assert protected_projection_ids(ScopedCursor([]),{'legacy'},boundary=boundary,publication=publication,
        additional_publications=[new])=={'old','alakol','legacy'}


def test_all_destructive_projection_queries_use_union_but_legacy_bridge_does_not(monkeypatch):
    from src.scope import hydro_dwh_prune as module

    class RecordingCursor(Cursor):
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def fetchone(self):
            return (0,)

    cursor = RecordingCursor([])

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def cursor(self):
            return cursor

        def commit(self):
            pass

    monkeypatch.setattr(module, "connect", lambda config: Connection())
    monkeypatch.setattr(module, "protected_projection_ids", lambda cur, ids: set(ids) | {"china-hpp", "meteo"})
    result = module.prune_dwh_to_scope({"kz"}, config=object())
    deletes = [(sql, params) for sql, params in cursor.queries if "DELETE FROM" in sql]
    assert len(deletes) == 3
    for sql, params in deletes:
        assert "ANY(%s)" in sql
        assert all(set(values) == {"kz", "china-hpp", "meteo"} for values in params)
        assert "fact_observation" not in sql
        assert "bridge_basin_scope_entity" not in sql
    bridge_inserts = [params for sql, params in cursor.queries if "INSERT INTO bridge_hydro_scope_entity" in sql]
    assert bridge_inserts == [("kz", "kz")]
    assert result["protected_projection_entities"] == 3


def test_cleanup_keeps_reviewed_registry_nodes_and_legacy_scope_separate(monkeypatch):
    from types import SimpleNamespace
    from src.scope import hydro_scope_cleanup as module

    entities = {key: SimpleNamespace(entity_id=key, entity_type=kind, canonical_name=key,
        metadata={"human_graph_hidden": True}) for key, kind in [
            ("kz", "hydropower_plant"), ("china", "hydropower_plant"),
            ("meteo", "meteorological_station"), ("outside", "hydropower_plant")]}
    registry = SimpleNamespace(all=lambda: list(entities.values()), entities=entities,
        _rebuild_lookup=lambda: None, save=lambda: None)
    monkeypatch.setattr(module, "EntityRegistry", lambda: registry)
    monkeypatch.setattr(module, "SemanticStore", lambda: SimpleNamespace(load_relations=lambda: [], load_assertions=lambda: []))
    monkeypatch.setattr(module, "compute_visible_entity_ids", lambda e, r: {"kz"})
    monkeypatch.setattr(module, "reviewed_connected_entity_ids", lambda: {"china", "meteo", "not-in-registry"})
    monkeypatch.setattr(module, "_backup_scope_state", lambda path: None)
    result = module.cleanup_scope(apply=True)
    assert result["visible_entity_ids"] == ["china", "kz", "meteo"]
    assert result["legacy_visible_entity_ids"] == ["kz"]
    assert all(not entities[key].metadata.get("human_graph_hidden") for key in ["kz", "china", "meteo"])
    assert entities["outside"].metadata["human_graph_hidden"] is True
