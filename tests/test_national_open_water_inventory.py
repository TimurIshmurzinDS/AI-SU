"""Inventory must expose evidence gaps, never publish geometry by name alone."""
import importlib.util

import pytest


def inventory(ids, entities, spatial):
    assert importlib.util.find_spec('backend.eo.national_inventory') is not None, 'National inventory is not implemented'
    from backend.eo.national_inventory import inventory_entities
    return inventory_entities(ids, entity_reader=lambda identity: entities.get(identity),
                              spatial_reader=lambda identity: spatial.get(identity, []))


def test_point_only_reference_entity_stays_blocked_not_a_complete_river():
    result = inventory(['ent_test'], {'ent_test':{'entity_id':'ent_test','entity_type':'river','canonical_name':'River'}},
                       {'ent_test':[{'geometry_role':'REPRESENTATIVE_POINT','geometry':{'type':'Point','coordinates':[50,45]}}]})
    assert result['records'][0]['state'] == 'BLOCKED'
    assert 'NO_SOURCE_BACKED_ANALYSIS_GEOMETRY' in result['records'][0]['blockers']
    assert result['processing_jobs_started'] == 0


def test_existing_line_without_identity_review_and_completeness_is_not_automatically_registered():
    result = inventory(['ent_test'], {'ent_test':{'entity_id':'ent_test','entity_type':'river','canonical_name':'River'}},
        {'ent_test':[{'canonical_entity_id':'ent_test','validation_status':'VALIDATED','geometry_role':'PHYSICAL_GEOMETRY',
          'geometry':{'type':'LineString','coordinates':[[50,45],[51,46]]},'source_checksum':'a'*64}]})
    row = result['records'][0]
    assert row['state'] == 'BLOCKED'
    assert row['geometry_candidates'][0]['geometry_type'] == 'LineString'
    assert 'GEOMETRY_COMPLETENESS_UNCONFIRMED' in row['blockers']
    assert 'REVIEWED_CANONICAL_BINDING_REQUIRED' in row['blockers']


def test_wrong_entity_geometry_is_not_a_candidate_even_if_its_label_matches():
    result = inventory(['ent_test'], {'ent_test':{'entity_id':'ent_test','entity_type':'river','canonical_name':'River'}},
        {'ent_test':[{'canonical_entity_id':'ent_other','validation_status':'VALIDATED','geometry_role':'PHYSICAL_GEOMETRY',
          'geometry':{'type':'LineString','coordinates':[[50,45],[51,46]]},'source_checksum':'a'*64}]})
    assert result['records'][0]['geometry_candidates'] == []


def test_missing_entity_or_unavailable_reader_yields_blocker_not_fake_identifier():
    result = inventory(['ent_missing'], {}, {})
    assert result['records'][0]['entity_id'] == 'ent_missing'
    assert result['records'][0]['blockers'] == ['CANONICAL_ENTITY_NOT_FOUND']


@pytest.mark.parametrize('ids', [['../path'], ['ent_test','ent_test'], []])
def test_invalid_inventory_inputs_rejected(ids):
    with pytest.raises(ValueError): inventory(ids, {}, {})
