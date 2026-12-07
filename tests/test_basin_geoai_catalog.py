import pytest
from shapely.geometry import box, mapping, Polygon

from scripts.build_basin_geoai_catalog import select_items, footprint_coverage
import scripts.build_basin_geoai_catalog as catalog


def item(identifier, geometry, collection='sentinel-2-l2a'):
    return {'id': identifier, 'collection': collection, 'geometry': mapping(geometry),
            'properties': {'datetime': '2024-06-01T00:00:00Z'}, 'assets': {}}


def test_real_basin_intersection_rejects_bbox_only_and_preserves_collections():
    basin = Polygon([(0, 0), (2, 0), (2, 2), (0, 2)], holes=[[(.5,.5),(1.5,.5),(1.5,1.5),(.5,1.5)]])
    rows = [item('outside', box(.6,.6,1.4,1.4)), item('a',box(0,0,.5,2)),
            item('a',box(0,0,.5,2)), item('a',box(0,0,.5,2),'landsat-c2-l2')]
    assert len(select_items(rows, basin)) == 2


def test_footprint_union_does_not_double_count_or_claim_observation():
    basin = box(70, 45, 72, 46)
    features = [item('a', box(70,45,71,46)), item('b',box(70,45,71,46))]
    result = footprint_coverage(features, basin, [('left', box(70,45,71,46)), ('right',box(71,45,72,46))])
    assert result['basin_footprint_fraction'] == pytest.approx(.5, rel=.001)
    assert result['zones'][0]['footprint_fraction'] == pytest.approx(1)
    assert result['zones'][1]['footprint_fraction'] == 0
    assert result['valid_pixel_coverage'] is None
    assert result['downloaded_imagery'] is False


def test_empty_catalog_is_explicit_zero_footprint_not_valid_zero_water():
    result = footprint_coverage([],box(70,45,71,46), [('z',box(70,45,71,46))])
    assert result['basin_footprint_fraction'] == 0
    assert result['valid_pixel_coverage'] is None


class Session:
    def __init__(self, pages):
        self.pages = iter(pages)
        self.urls = []
    def mount(self, *args):
        pass
    def request(self, method, url, **kwargs):
        self.urls.append(url)
        payload = next(self.pages)
        class Response:
            def raise_for_status(self):
                pass
            def json(self):
                return payload
        return Response()


def test_catalog_rejects_truncated_response_even_without_next_link(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, 'ROOT', tmp_path)
    session = Session([{'features':[item('a',box(0,0,1,1))], 'numberMatched':2, 'links':[]}])
    with pytest.raises(ValueError, match='incomplete'):
        catalog.acquire('sentinel-2-l2a',[0,0,1,1],'2024-06-01/2024-06-30',tmp_path/'raw',session)


def test_catalog_follows_all_pages_and_rejects_foreign_host(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, 'ROOT', tmp_path)
    a = {'features':[item('a',box(0,0,1,1))], 'numberMatched':2,
         'links':[{'rel':'next','href':catalog.ENDPOINT+'?next=2'}]}
    b = {'features':[item('b',box(0,0,1,1))], 'links':[]}
    values,pages = catalog.acquire('sentinel-2-l2a',[0,0,1,1],'2024',tmp_path/'ok',Session([a,b]))
    assert len(values) == len(pages) == 2
    a['links'][0]['href'] = 'https://untrusted.example/next'
    with pytest.raises(ValueError, match='endpoint'):
        catalog.acquire('sentinel-2-l2a',[0,0,1,1],'2024',tmp_path/'bad',Session([a]))
