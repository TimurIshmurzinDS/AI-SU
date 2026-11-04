from scripts.harvest_osm_waterbody_names import match_waterbody_names, water_polygon


def test_waterbody_name_requires_polygon_overlap_not_just_a_nearby_label():
    osm = {"type": "way", "id": 42, "tags": {"name": "Алакөл"}, "geometry": [
        {"lon": lon, "lat": lat} for lon, lat in [(80, 45), (81, 45), (81, 46), (80, 46), (80, 45)]
    ]}
    def row(identifier, ring):
        return {"source_feature_id": identifier, "feature_type": "lake_polygon",
                "geometry_json": {"type": "Polygon", "coordinates": [ring]}}
    rows = [row("matched", [(80, 45), (81, 45), (81, 46), (80, 46), (80, 45)]),
            row("nearby", [(81.1, 45), (81.5, 45), (81.5, 46), (81.1, 46), (81.1, 45)])]
    links = match_waterbody_names(rows, [osm])
    assert list(links) == ["matched"]
    assert links["matched"]["feature_name"] == "Алакөл"
    assert links["matched"]["intersection_over_union"] == 1


def test_open_waterway_cannot_be_mistaken_for_a_named_lake_polygon():
    assert water_polygon({"type": "way", "geometry": [
        {"lon": 80, "lat": 45}, {"lon": 81, "lat": 45}, {"lon": 81, "lat": 46}
    ]}) is None
