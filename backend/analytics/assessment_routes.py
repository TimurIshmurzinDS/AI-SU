"""Authenticated evidence dossiers and explicitly hypothetical assessments."""
from __future__ import annotations
import logging
import re
from typing import Any, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from backend.auth.dependencies import get_current_user
from .assessment_evidence import assessment_inventory, entity_evidence
from .hydropower_assessment import assess_hydropower
from .impact_assessment import assess_impacts
from .energy_units import normalization_audit
from .national_context import national_context
from .pilot_service import pilot_inventory
from .basin_coverage import basin_coverage, full_basin_hpp_inventory, basin_boundary
from .basin_reference import basin_reference
from .basin_linkage import basin_linkage
from .basin_satellite import basin_satellite
from .basin_water_satellite_pairs import water_satellite_pairs
from .basin_jrc import basin_jrc
from .basin_population import basin_population

router = APIRouter(prefix='/assessment', tags=['assessment'], dependencies=[Depends(get_current_user)])
logger = logging.getLogger(__name__)
_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$')

class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    entity_id: str | None = Field(default=None, max_length=256)
    inputs: dict[str, Any] = Field(default_factory=dict)

def _call(function, *args):
    try:
        return function(*args)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception('Assessment failed')
        raise HTTPException(503, detail='Assessment source temporarily unavailable') from exc

def _dossier(entity_id: str):
    if not _ID.fullmatch(entity_id):
        raise HTTPException(400, detail='Invalid canonical entity ID')
    result = _call(entity_evidence, entity_id)
    if result.get('status') == 'not_found':
        raise HTTPException(404, detail='Canonical entity not found')
    if result.get('status') == 'unavailable' or not result.get('entity'):
        raise HTTPException(503, detail='Canonical entity evidence temporarily unavailable')
    return result

@router.get('/inventory')
def inventory(scope: Literal['all','ili-balkhash','ili-balkhash-full'] = 'all'):
    function={'all':assessment_inventory,'ili-balkhash':pilot_inventory,'ili-balkhash-full':full_basin_hpp_inventory}[scope]
    return {'ok': True, 'data': _call(function)}

@router.get('/entities/{entity_id}')
def evidence(entity_id: str):
    return {'ok': True, 'data': _dossier(entity_id)}

@router.get('/basin-coverage')
def basin():
    return {'ok': True, 'data': _call(basin_coverage)}

@router.get('/basin-boundary')
def full_boundary():
    return _call(basin_boundary)

@router.get('/basin-linkage')
def linked_basin(node_id: str | None = Query(None, min_length=1, max_length=256),
                 limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
    return {'ok':True,'data':_call(lambda:basin_linkage(node_id=node_id,limit=limit,offset=offset))}

@router.get('/basin-satellite')
def reference_satellite(reference_feature_id: str | None = Query(None,max_length=64),
                        limit: int = Query(50,ge=1,le=100),offset: int = Query(0,ge=0,le=100000)):
    return {'ok':True,'data':_call(lambda:basin_satellite(reference_feature_id,limit,offset))}

@router.get('/water-satellite-pairs/{entity_id}')
def paired_water_evidence(entity_id: str):
    if not _ID.fullmatch(entity_id):raise HTTPException(400,detail='Invalid canonical entity ID')
    return {'ok':True,'data':_call(water_satellite_pairs,entity_id)}

@router.get('/basin-jrc')
def historical_water(zone_id: str | None = Query(None,max_length=64),month: str | None = Query(None,max_length=7),
                     reference_feature_id: str | None = Query(None,max_length=64),
                     limit: int = Query(50,ge=1,le=100),offset: int = Query(0,ge=0,le=100000)):
    return {'ok':True,'data':_call(lambda:basin_jrc(zone_id,month,reference_feature_id,limit,offset))}

@router.get('/basin-population')
def historical_population(zone_id: str = Query('ili-balkhash-full-basin',max_length=64),year: int = Query(2020)):
    return {'ok':True,'data':_call(basin_population,zone_id,year)}

@router.get('/basin-evidence-bundle')
def connected_month(zone_id: str = Query('ili-balkhash-full-basin',max_length=64),
                    month: str = Query(...,max_length=7),population_year: int = Query(2020)):
    from .basin_evidence_bundle import basin_evidence_bundle
    return {'ok':True,'data':_call(basin_evidence_bundle,zone_id,month,population_year)}

@router.get('/basin-reference')
def reference_features(
    feature_type: Literal['subbasin_l7','subbasin_l12','river_reach','lake_polygon','reservoir_polygon'] | None = None,
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
):
    return _call(lambda: basin_reference(feature_type=feature_type, limit=limit, offset=offset))

def _scenario(request: ScenarioRequest, calculator):
    if 'entity_id' in request.inputs:
        raise HTTPException(400, detail='Specify entity_id at request level only')
    context = _dossier(request.entity_id) if request.entity_id else None
    result = _call(calculator, request.inputs)
    return {'ok': True, 'data': {
        **result, 'evidence_context': context,
        'entity_id': request.entity_id,
        'context_used_as_calculation_input': False,
    }}

@router.post('/hydropower')
def hydropower(request: ScenarioRequest):
    return _scenario(request, assess_hydropower)

@router.post('/impacts')
def impacts(request: ScenarioRequest):
    return _scenario(request, assess_impacts)

@router.get('/normalization')
def normalization():
    return {'ok': True, 'data': _call(normalization_audit)}

@router.get('/national-context')
def context():
    return {'ok': True, 'data': _call(national_context)}
