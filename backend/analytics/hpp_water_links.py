"""Public documentary HPP/water links; no hydraulic or causal inference."""
import json


def append_hpp_water_links(reader, result, entity_id):
    rows = reader.rows('reviewed_hpp_water_links', '''SELECT link_id,hpp_entity_id,
        water_entity_id,relation_type,source_id,source_url,source_sha256,source_locator,
        metadata_json FROM reviewed_hpp_water_link
        WHERE hpp_entity_id=:id OR water_entity_id=:id ORDER BY link_id LIMIT :limit''',
        {'id': entity_id, 'limit': 201}, optional=True)
    relation_ids = {r.get('id') for r in result['relations']}
    source_ids = {s.get('source_id', s.get('asset_id')) for s in result['sources']}
    for row in rows:
        raw = row.get('metadata_json')
        try:
            metadata = raw if isinstance(raw, dict) else json.loads(raw or '{}')
        except (ValueError, TypeError):
            metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}
        # Explicit public fields only: never pass archive paths or arbitrary metadata.
        proof = {key: row[key] for key in ('source_id','source_url','source_sha256','source_locator')}
        proof['quote'] = metadata.get('quote')
        chain = [{key: item.get(key) for key in
                  ('source_id','source_url','source_sha256','source_locator','quote')}
                 for item in metadata.get('evidence_chain', []) if isinstance(item, dict)]
        if row['link_id'] not in relation_ids:
            result['relations'].append({
                'id': row['link_id'], 'subject_id': row['hpp_entity_id'],
                'object_id': row['water_entity_id'], 'predicate': row['relation_type'],
                'evidence_type': 'EXPLICIT_ARCHIVED_DOCUMENT',
                'verification_status': 'ARCHIVE_HASH_QUOTE_AND_CANONICAL_ENDPOINTS_VERIFIED',
                'causal_inference_allowed': False, 'quantitative_flow_inference_allowed': False,
                'provenance': {**proof, 'evidence_chain': chain}, 'depends_on': [],
                'source_ids': list(dict.fromkeys(p['source_id'] for p in [proof,*chain] if p.get('source_id'))),
                'limitations': metadata.get('limitations', []),
            })
            relation_ids.add(row['link_id'])
        for item in [proof, *chain]:
            sid = item.get('source_id')
            if sid and sid not in source_ids:
                result['sources'].append({'asset_id':sid, 'source_id':sid,
                    'source_url':item.get('source_url'), 'sha256':item.get('source_sha256'),
                    'metadata_origin':'reviewed_hpp_water_link'})
                source_ids.add(sid)
