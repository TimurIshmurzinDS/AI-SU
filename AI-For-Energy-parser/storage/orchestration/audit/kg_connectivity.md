# Knowledge Graph connectivity

| Metric | Before | After |
|---|---:|---:|
| Application entities | 239 | 226 |
| Orphans | 3 | 8 |
| Unexplained orphans | 0 | 0 |
| Degree 1 | 71 | 72 |
| Degree 2 | 41 | 31 |
| Average degree | 3.071 | 3.027 |
| Median degree | 3 | 3.0 |

## Coverage

- Stations: {'total': 104, 'with_river': 80, 'with_region': 0, 'with_observes': 73, 'with_observation_summary': 25, 'orphans': 8}
- HPP: {'total': 36, 'with_river': 4, 'with_reservoir': 2, 'with_region': 36, 'with_owner': 4, 'with_operator': 25, 'orphans': 0}
- Rivers: {'total': 56, 'with_station_relations': 50, 'with_hpp_relations': 3, 'with_topology': 15, 'orphans': 0}
- Water bodies: {'total': 6, 'connected_to_river_hpp_region': 6, 'orphans': 0}

## Remaining explained orphans

- `ent_1f58c2ad15895dc0b1e9ca4cf7ad393c` — Серкебулак - устье (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_3bec42ffcc2059be9c1ebd36da917185` — Нарынкол - с. Нарынкол (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_43074a1d3be9519b96b0c9213e3d6ec5` — Каракол - с.Таскескен (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_43373f72be665954a88297a123580835` — Каратурук - разв.Каратурук (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_5c8c6494bb3d51f8aac8eb51f7e61ae8` — Аксу - с.Аксу (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_5ef87450d3f95c2ead02215bc06051ec` — Акшокы - с. Акшокы (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_c3616d75694b5fe185a9d7103ddc7b11` — Сарысай - устье (hydrological_station): `INSUFFICIENT_EVIDENCE`.
- `ent_d2f00441123b5999963b4a2500bbcb9f` — Баканас - пос.Баршатас (с.Чубартау) (hydrological_station): `INSUFFICIENT_EVIDENCE`.

## Graph Explorer E2E

- hydrological_station: Шилик - с. Малыбай — nodes=5, edges=4, domain_edges=3, PASS.
- hydropower_plant: Moynak hydroelectric plant — nodes=8, edges=7, domain_edges=6, PASS.
- river: Ile — nodes=25, edges=24, domain_edges=23, PASS.
- reservoir: Қапшағай су қоймасы — nodes=9, edges=8, domain_edges=7, PASS.
- organization: ТОО «Каскад КГЭС» — nodes=7, edges=10, domain_edges=9, PASS.

## Acceptance checks

`{'all_target_entities_have_explained_connectivity': True, 'all_relations_have_provenance': True, 'all_application_entities_projected': True, 'representative_graph_explorer_paths': True, 'numeric_observation_triples_prohibited': True}`
