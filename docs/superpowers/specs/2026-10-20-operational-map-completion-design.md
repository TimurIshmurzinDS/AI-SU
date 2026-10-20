# AI-SU Operational Map Completion — Design Addendum

**Date:** 2026-10-20  
**Status:** approved by direct user instruction  
**Parent spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Outcome

The map must read as a national water operations console, not as a point catalogue. All eight Kazakhstan water-management basins are visible, named, selectable, and visually distinct at national zoom. Rivers and water polygons are the primary selectable geography. Point-only assets use category-specific infrastructure symbols and national zoom uses aggregation/decluttering rather than a field of circles.

The data pipeline operates on Kazakhstan as a country scope. It schedules public/authorised water, hydropower, reference hydrography, GFS, AIFS, and satellite stages explicitly, while preserving provenance and reporting unavailable sources as blockers instead of fabricating coverage.

## Map grammar

- Basin polygons have stable colours, readable permanent labels, an active outline, and a national overview action.
- Administrative regions are a separate optional boundary layer.
- River reaches are clickable along their rendered geometry with a wider invisible hit corridor.
- Physical reservoir/lake geometries replace point symbols when available.
- HPP, gauge, reservoir, lake, and other point-only objects use semantic SVG symbols. No operational object is rendered as a generic Leaflet circle.
- River representative points are hidden at national zoom and are only exposed as a fallback when no physical line is available at a detail zoom.
- Dense point-only assets are aggregated into typed count badges at national zoom and expand to semantic symbols as the user zooms.
- Selection is expressed through geometry emphasis and a symbol state, not by enlarging a circle.

## Workbench layout

- The map stays dominant and begins with a calm national overview.
- The left rail is organised by Water, Boundaries, Observations, Forecast, Satellite, and Relations.
- Layer controls expose availability, count, opacity where meaningful, and a plain-language blocker where unavailable.
- Forecast model/run/variable controls remain inside the Forecast group; the timeline appears only for a real selected run.
- Satellite products are called Satellite data/products; EO/STAC/provider-debug terminology is not shown as a primary map layer.
- The right inspector is contextual and remains focused on verified measurements, topology, forecast, satellite evidence, and provenance.

## Separate Weather forecast workspace

- The primary navigation adds a separate `Weather forecast` route. Hydrology keeps its own national operational map; weather is not squeezed into the hydrology layer rail.
- The weather workspace is map-first: thematic rail on the left, model/run/source and selected layer in a compact top control, a value legend on-map, and a full-width time line at the bottom.
- Themes are `Weather`, `Soil`, `Fire`, `Snow and ice`, and `Hydrometeorology`. Each theme exposes only layers supported by the selected run and marks unsupported layers unavailable with the exact missing variable/source.
- `Weather` includes wind, precipitation, 2 m temperature, humidity, clouds, pressure, convection and explicit lightning when supplied.
- `Soil` includes source-supported soil temperature depths and later soil-moisture products without pretending unavailable levels exist.
- `Fire` separates forecast fire-weather danger from observed satellite active fires. Forecast danger is labelled as a derived diagnostic with its method/version; active fires require an artifact-backed NASA FIRMS or equivalent authorised catalogue item.
- `Snow and ice` includes snow depth/accumulation and supported freezing diagnostics. `Hydrometeorology` groups precipitation, snow and soil signals relevant to runoff/flood preparation.
- GFS/AIFS model changes immediately recalculate the available layer set, exact valid times, time step and maximum horizon.

## National ingestion

- The renewable/hydropower registry accepts every Kazakhstan hydropower row, not the legacy Almaty/Jetisu/partial-Jambyl slice.
- The production source plan includes Kazakhstan-wide Kazhydromet, data.egov, GeoNames, OSM water objects, HydroLAKES/HydroRIVERS/HydroBASINS country subsets when source assets are available, official basin/administrative publications, and topology/coverage publication.
- Missing optional public sources are explicit non-fatal blockers. Protected sources stay excluded.
- GFS and AIFS are both first-class scheduled models with bounded Kazakhstan acquisition and operator-selectable variable profiles.
- Satellite catalogue refresh remains artifact-backed and never invents imagery.

## Acceptance

1. A national map screenshot visibly shows eight named basin areas without opening a menu.
2. No `.leaflet-circle-marker-pane` operational symbol or `L.circleMarker` object renderer remains for asset rendering; only non-object effects may use circles.
3. A 12k-feature fixture stays responsive through aggregation/LOD.
4. Clicking river geometry opens one river inspector from different points along the reach.
5. GFS and AIFS appear with their discovered, model-specific horizons and exact valid times.
6. Parser plans cover all Kazakhstan regions and list national reference/satellite/forecast stages.
7. Frontend, backend, parser, container smoke, portable bundle verification, and release validation pass.
8. `/weather` is a separate navigation destination with themed layers, GFS/AIFS selection, model-specific timeline, legend, wind particles, and explicit unavailable states.

