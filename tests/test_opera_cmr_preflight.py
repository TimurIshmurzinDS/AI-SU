from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import box

from scripts.opera_cmr_preflight import (
    build_search_params,
    filter_granules_to_aoi,
    search_collection,
    load_component_geometry,
)


class Response:
    def __init__(self, entries, *, headers=None, content=None):
        self.headers = headers or {}
        self.content = content if content is not None else json.dumps(
            {"feed": {"entry": entries}}
        ).encode()

    def raise_for_status(self):
        return None

    def json(self):
        return json.loads(self.content)


class Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, *, params, headers, timeout, stream):
        self.calls.append({"url": url, "params": params, "headers": headers,
                           "timeout": timeout, "stream": stream})
        return self.responses.pop(0)


def test_monthly_count_inventory_returns_compact_calendar_without_granule_lists():
    from scripts.opera_cmr_preflight import query_monthly_counts

    session = Session([
        Response([{"id": "HLS-MAY", "time_start": "2024-05-03T10:00:00Z"}],
                 headers={"CMR-Hits": "12", "CMR-Search-After": "more-may"}),
        Response([], headers={"CMR-Hits": "0"}),
    ])
    result = query_monthly_counts(
        "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-06-30",
        session=session,
    )

    assert result == [
        {"month": "2024-05", "cmr_bbox_query_hits": 12,
         "sample_granule_id": "HLS-MAY", "sample_time_start": "2024-05-03T10:00:00Z",
         "metadata_sample_truncated": True},
        {"month": "2024-06", "cmr_bbox_query_hits": 0,
         "sample_granule_id": None, "sample_time_start": None,
         "metadata_sample_truncated": False},
    ]
    assert len(session.calls) == 2
    assert [call["params"]["temporal"] for call in session.calls] == [
        "2024-05-01T00:00:00Z,2024-05-31T23:59:59Z",
        "2024-06-01T00:00:00Z,2024-06-30T23:59:59Z",
    ]
    assert all(call["params"]["page_size"] == 1 for call in session.calls)


def test_monthly_count_inventory_rejects_partial_or_oversized_ranges_before_network():
    from scripts.opera_cmr_preflight import query_monthly_counts

    session = Session([])
    with pytest.raises(ValueError, match="CMR_MONTH_RANGE_MUST_ALIGN_TO_CALENDAR_MONTHS"):
        query_monthly_counts("C2617126679-POCLOUD", box(74, 44, 78, 47),
                             "2024-05-02", "2024-06-30", session=session)
    with pytest.raises(ValueError, match="CMR_MONTH_COUNT_LIMIT_EXCEEDED"):
        query_monthly_counts("C2617126679-POCLOUD", box(74, 44, 78, 47),
                             "2023-01-01", "2026-01-31", session=session)
    assert session.calls == []


def test_monthly_count_inventory_fails_closed_when_cmr_omits_hit_count():
    from scripts.opera_cmr_preflight import query_monthly_counts

    with pytest.raises(ValueError, match="CMR_HITS_HEADER_MISSING"):
        query_monthly_counts(
            "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
            session=Session([Response([])]),
        )


def test_cli_writes_count_only_report_without_granule_archive(tmp_path, monkeypatch):
    import scripts.opera_cmr_preflight as preflight

    monkeypatch.setattr(preflight, "load_component_geometry", lambda *_: {
        "geometry": box(74, 44, 78, 47), "component_id": "balkhash-search-envelope-5km-v1",
        "object_scope": "BALKHASH_LAKE", "geometry_sha256": "a" * 64,
    })
    monkeypatch.setattr(preflight, "query_monthly_counts", lambda *args, **kwargs: [{
        "month": "2024-05", "cmr_bbox_query_hits": 7, "sample_granule_id": "G1",
        "sample_time_start": "2024-05-03T10:00:00Z", "metadata_sample_truncated": True,
    }])
    output = tmp_path / "monthly-counts.json"
    status = preflight.main([
        "--aoi", "balkhash-search-envelope-5km-v1", "--start", "2024-05-01",
        "--end", "2024-05-31", "--collection", "DSWX_HLS_V1",
        "--monthly-counts-only", "--output", str(output),
    ])
    assert status == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["query_mode"] == "MONTHLY_CMR_HITS_ONLY"
    assert report["results"][0]["monthly_counts"][0]["cmr_bbox_query_hits"] == 7
    assert "granules" not in report["results"][0]
    assert report["assets_downloaded"] == 0


def test_cli_fails_closed_without_report_when_count_header_is_invalid(tmp_path, monkeypatch, capsys):
    import scripts.opera_cmr_preflight as preflight

    monkeypatch.setattr(preflight, "load_component_geometry", lambda *_: {
        "geometry": box(74, 44, 78, 47), "component_id": "balkhash-search-envelope-5km-v1",
        "object_scope": "BALKHASH_LAKE", "geometry_sha256": "a" * 64,
    })
    monkeypatch.setattr(preflight, "query_monthly_counts", lambda *_args, **_kwargs: (
        (_ for _ in ()).throw(ValueError("CMR_HITS_HEADER_MISSING"))))
    output = tmp_path / "invalid-counts.json"
    status = preflight.main([
        "--aoi", "balkhash-search-envelope-5km-v1", "--start", "2024-05-01",
        "--end", "2024-05-31", "--collection", "DSWX_HLS_V1",
        "--monthly-counts-only", "--output", str(output),
    ])
    captured = capsys.readouterr()
    assert status == 2
    assert '"status": "CMR_INVALID_RESPONSE"' in captured.err
    assert "CMR_HITS_HEADER_MISSING" in captured.err
    assert output.exists() is False


def test_build_search_params_uses_cmr_bbox_and_inclusive_month_range():
    params = build_search_params(
        "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31"
    )
    assert params == {
        "collection_concept_id": "C2617126679-POCLOUD",
        "bounding_box": "74,44,78,47",
        "temporal": "2024-05-01T00:00:00Z,2024-05-31T23:59:59Z",
        "page_size": 100,
    }


def test_search_collection_uses_search_after_and_stops_after_final_page():
    session = Session([
        Response([{"id": "G1"}], headers={"CMR-Hits": "2", "CMR-Search-After": '["next"]'}),
        Response([{"id": "G2"}], headers={"CMR-Hits": "2"}),
    ])
    result = search_collection(
        "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
        session=session, page_size=1, max_pages=3, max_results=10,
    )
    assert [row["id"] for row in result["granules"]] == ["G1", "G2"]
    assert result["truncated"] is False
    assert session.calls[1]["headers"]["CMR-Search-After"] == '["next"]'
    assert session.calls[1]["params"] == session.calls[0]["params"]
    assert all(call["url"] == "https://cmr.earthdata.nasa.gov/search/granules.json" for call in session.calls)
    assert all(call["stream"] is True for call in session.calls)


def test_search_collection_preserves_revision_and_data_access_urls_only():
    session = Session([Response([{
        "id": "G1", "revision_date": "2025-06-01T00:00:00Z", "granule_size": "1.25",
        "links": [
            {"href": "https://example.org/protected.tif", "rel": "https://esipfed.org/ns/fedsearch/1.1/data#",
             "title": "COG"},
            {"href": "https://example.org/browse.png", "rel": "https://esipfed.org/ns/fedsearch/1.1/browse#",
             "title": "Browse"},
        ],
    }])])
    result = search_collection(
        "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
        session=session, page_size=1, max_pages=1, max_results=10,
    )
    assert result["granules"][0]["revision_date"] == "2025-06-01T00:00:00Z"
    assert result["granules"][0]["granule_size"] == "1.25"
    assert result["granules"][0]["data_links"] == [{
        "href": "https://example.org/protected.tif",
        "rel": "https://esipfed.org/ns/fedsearch/1.1/data#", "title": "COG",
    }]


def test_search_collection_marks_page_cap_instead_of_silently_claiming_complete():
    session = Session([
        Response([{"id": "G1"}], headers={"CMR-Search-After": "next"}),
    ])
    result = search_collection(
        "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
        session=session, page_size=1, max_pages=1, max_results=10,
    )
    assert result["truncated"] is True
    assert result["stop_reason"] == "MAX_PAGES_REACHED"


def test_search_collection_rejects_repeated_search_after_token():
    session = Session([
        Response([{"id": "G1"}], headers={"CMR-Search-After": "same"}),
        Response([{"id": "G2"}], headers={"CMR-Search-After": "same"}),
    ])
    with pytest.raises(ValueError, match="CMR_PAGINATION_STALLED"):
        search_collection(
            "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
            session=session, page_size=1, max_pages=3, max_results=10,
        )
    assert len(session.calls) == 2


def test_filter_granules_exactly_intersects_declared_cmr_polygon_footprints():
    # CMR polygon coordinates use longitude/latitude order.
    entries = [
        {"id": "G-inside", "polygons": ["75 45 76 45 76 46 75 46 75 45"]},
        {"id": "G-outside", "polygons": ["70 40 71 40 71 41 70 41 70 40"]},
        {"id": "G-box-only", "boxes": ["44.1 74.1 44.9 74.9"]},
    ]
    result = filter_granules_to_aoi(entries, box(74, 44, 78, 47))
    assert [(item["id"], item["spatial_match"]) for item in result] == [
        ("G-inside", "INTERSECTS_FOOTPRINT"),
        ("G-box-only", "BBOX_CANDIDATE_ONLY"),
    ]


def test_monthly_summary_separates_exact_footprints_from_bbox_only_candidates():
    from scripts.opera_cmr_preflight import summarize_months

    summary = summarize_months([
        {"id": "G1", "time_start": "2024-05-03T10:00:00Z", "spatial_match": "INTERSECTS_FOOTPRINT"},
        {"id": "G2", "time_start": "2024-05-04T10:00:00Z", "spatial_match": "BBOX_CANDIDATE_ONLY"},
        {"id": "G3", "time_start": "2024-06-01T10:00:00Z", "spatial_match": "INTERSECTS_FOOTPRINT"},
        {"id": "G4", "spatial_match": "BBOX_CANDIDATE_ONLY"},
    ], "2024-05-01", "2024-07-31")
    assert summary == [
        {"month": "2024-05", "footprint_intersections": 1, "bbox_candidates_only": 1},
        {"month": "2024-06", "footprint_intersections": 1, "bbox_candidates_only": 0},
        {"month": "2024-07", "footprint_intersections": 0, "bbox_candidates_only": 0},
        {"month": "UNKNOWN_DATE", "footprint_intersections": 0, "bbox_candidates_only": 1},
    ]


def test_load_component_geometry_rejects_changed_geojson_checksum(tmp_path: Path):
    from backend.eo.aoi_registry import build_component, build_registry

    source = {
        "source_name": "test source", "source_url": "https://example.org/aoi",
        "source_sha256": "a" * 64, "retrieved_at": "2026-10-27T00:00:00Z",
        "evidence_geometry_kind": "PHYSICAL_POLYGON",
    }
    geometry = {"type": "Polygon", "coordinates": [[[74, 44], [75, 44], [75, 45], [74, 45], [74, 44]]]}
    scopes = ["BALKHASH_LAKE", "ILI_DELTA", "ILI_KAZAKHSTAN_RIVER"]
    components = [build_component(
        component_id=f"component-{index}", object_scope=scope,
        geometry_role="PHYSICAL_REFERENCE_GEOMETRY", geometry=geometry, source=source,
        method="test geometry", limitations=["test-only"], complete_reference_geometry=True,
    ) for index, scope in enumerate(scopes)]
    manifest = build_registry(components, registry_version="test-1")
    features = [{"type": "Feature", "properties": {key: value for key, value in item.items()
                if key != "geometry"} | {"geometry_ref": f"#${item['component_id']}"},
                "geometry": json.loads(json.dumps(item["geometry"]))} for item in components]
    # Mutate one vertex but retain the manifest and per-feature checksums.
    features[0]["geometry"]["coordinates"][0][0][0] = 73.5
    geojson = {"type": "FeatureCollection", "schema": manifest["schema"],
               "registry_version": manifest["registry_version"],
               "components_sha256": manifest["components_sha256"], "features": features}
    (tmp_path / "aoi-registry-v1.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "aoi-registry-v1.geojson").write_text(json.dumps(geojson), encoding="utf-8")
    with pytest.raises(ValueError, match="AOI_REGISTRY_GEOMETRY_CHECKSUM_MISMATCH"):
        load_component_geometry(tmp_path, "component-0")


def test_load_component_geometry_reads_checksum_verified_production_aoi():
    component = load_component_geometry(
        Path("backend/resources/open-water-aois"), "balkhash-search-envelope-5km-v1"
    )
    assert component["geometry_sha256"] == "f74eb27541781295c0f75d0643d80c4c020870acb0c43ddbde8706536d4c2a5b"
    assert component["geometry_role"] == "SEARCH_ENVELOPE"
def test_search_collection_rejects_oversized_metadata_before_json_parse():
    session = Session([Response([], content=b"x" * 33)])
    with pytest.raises(ValueError, match="CMR_RESPONSE_SIZE_LIMIT"):
        search_collection(
            "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
            session=session, page_size=1, max_pages=1, max_results=10,
            max_response_bytes=32,
        )


def test_search_collection_preserves_http_status_errors_for_cli_diagnostics():
    import requests

    class ErrorResponse:
        headers = {}

        def raise_for_status(self):
            response = requests.Response()
            response.status_code = 429
            raise requests.HTTPError("rate limited", response=response)

        def close(self):
            return None

    class HttpErrorSession:
        def get(self, *args, **kwargs):
            return ErrorResponse()

    with pytest.raises(requests.HTTPError) as error:
        search_collection(
            "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
            session=HttpErrorSession(), page_size=1, max_pages=1, max_results=1,
        )
    assert error.value.response.status_code == 429


def test_search_collection_caps_total_metadata_bytes_across_pages():
    session = Session([
        Response([{"id": "G1"}], headers={"CMR-Search-After": "next"}),
        Response([{"id": "G2"}], headers={"CMR-Search-After": "last"}),
    ])
    with pytest.raises(ValueError, match="CMR_TOTAL_RESPONSE_SIZE_LIMIT"):
        search_collection(
            "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
            session=session, page_size=1, max_pages=3, max_results=10,
            max_response_bytes=50, max_total_response_bytes=50,
        )


def test_search_collection_validates_limits_before_network_access():
    session = Session([])
    with pytest.raises(ValueError, match="CMR_QUERY_LIMIT_INVALID"):
        search_collection(
            "C2617126679-POCLOUD", box(74, 44, 78, 47), "2024-05-01", "2024-05-31",
            session=session, page_size=201,
        )
    assert session.calls == []


def test_cli_reports_network_blocker_without_traceback_or_false_report(tmp_path, monkeypatch, capsys):
    import scripts.opera_cmr_preflight as preflight

    monkeypatch.setattr(preflight, "load_component_geometry", lambda *_: {
        "geometry": box(74, 44, 78, 47), "component_id": "balkhash-search-envelope-5km-v1",
        "object_scope": "BALKHASH_LAKE", "geometry_sha256": "a" * 64,
    })

    def unavailable(*_args, **_kwargs):
        import requests
        raise requests.ConnectionError("private diagnostic must not be printed")

    monkeypatch.setattr(preflight, "search_collection", unavailable)
    output = tmp_path / "preflight.json"
    status = preflight.main([
        "--aoi", "balkhash-search-envelope-5km-v1", "--start", "2024-05-01",
        "--end", "2024-05-31", "--collection", "DSWX_HLS_V1", "--output", str(output),
    ])
    captured = capsys.readouterr()
    assert status == 2
    assert '"status": "CMR_UNAVAILABLE"' in captured.err
    assert "Traceback" not in captured.err and "private diagnostic" not in captured.err
    assert output.exists() is False
