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
from .hydropower_potential import (
    DEFAULT_DISCOUNT_RATE,
    DEFAULT_TARIFF_KZT_KWH,
    assess_plant_potential,
    basin_hydropower_summary,
    calculate_hydropower_potential,
    get_plant_catalog,
)
from .hydropower_optimizer import (
    full_basin_optimization_report,
    optimize_basin_portfolio_milp,
    optimize_reservoir_dispatch,
    optimize_robust_multiyear_dispatch,
)
from .impact_assessment import assess_impacts
from .energy_units import normalization_audit
from .national_context import national_context
from .pilot_service import pilot_inventory
from .basin_coverage import basin_coverage, full_basin_hpp_inventory, basin_boundary
from .basin_reference import basin_reference
from .basin_scope import DEFAULT_SCOPE,config, LEGACY_SCOPE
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

def _unavailable_scope_product(scope_id):
    _call(config,scope_id)
    return {'status':'unavailable_for_requested_scope','scope_id':scope_id,'records':[],
        'reason':'No independently reviewed publication for this product in the requested scope; historical-scope data is not substituted.'}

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
def inventory(scope: Literal['all','ili-balkhash','ili-balkhash-full','balkhash-alakol-kz-v1'] = 'all',scope_id: str | None = None):
    if scope_id is not None or scope=='balkhash-alakol-kz-v1':
        return {'ok':True,'data':_call(lambda:full_basin_hpp_inventory(scope_id=scope_id or scope))}
    function={'all':assessment_inventory,'ili-balkhash':pilot_inventory,'ili-balkhash-full':lambda:full_basin_hpp_inventory(scope_id=LEGACY_SCOPE)}[scope]
    return {'ok': True, 'data': _call(function)}

@router.get('/entities/{entity_id}')
def evidence(entity_id: str):
    return {'ok': True, 'data': _dossier(entity_id)}

@router.get('/basin-coverage')
def basin(scope_id: str = DEFAULT_SCOPE):
    return {'ok': True, 'data': _call(lambda:basin_coverage(scope_id=scope_id))}

@router.get('/basin-boundary')
def full_boundary(scope_id: str = DEFAULT_SCOPE):
    return _call(basin_boundary,scope_id)

@router.get('/basin-linkage')
def linked_basin(node_id: str | None = Query(None, min_length=1, max_length=256),
                 limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),scope_id: str = DEFAULT_SCOPE):
    return {'ok':True,'data':_call(lambda:basin_linkage(node_id=node_id,limit=limit,offset=offset,scope_id=scope_id))}

@router.get('/basin-satellite')
def reference_satellite(reference_feature_id: str | None = Query(None,max_length=64),
                        limit: int = Query(50,ge=1,le=100),offset: int = Query(0,ge=0,le=100000),scope_id: str = DEFAULT_SCOPE):
    return {'ok':True,'data':_call(lambda:basin_satellite(reference_feature_id,limit,offset,scope_id=scope_id))}

@router.get('/water-satellite-pairs/{entity_id}')
def paired_water_evidence(entity_id: str,scope_id: str = DEFAULT_SCOPE):
    if scope_id!=LEGACY_SCOPE:return {'ok':True,'data':_unavailable_scope_product(scope_id)}
    if not _ID.fullmatch(entity_id):raise HTTPException(400,detail='Invalid canonical entity ID')
    return {'ok':True,'data':_call(water_satellite_pairs,entity_id)}

@router.get('/basin-jrc')
def historical_water(zone_id: str | None = Query(None,max_length=64),month: str | None = Query(None,max_length=7),
                     reference_feature_id: str | None = Query(None,max_length=64),
                     limit: int = Query(50,ge=1,le=100),offset: int = Query(0,ge=0,le=100000),scope_id: str = DEFAULT_SCOPE):
    return {'ok':True,'data':_call(lambda:basin_jrc(zone_id,month,reference_feature_id,limit,offset,scope_id=scope_id))}

@router.get('/basin-population')
def historical_population(zone_id: str = Query('ili-balkhash-full-basin',max_length=64),year: int = Query(2020),scope_id: str = DEFAULT_SCOPE):
    if scope_id!=LEGACY_SCOPE:return {'ok':True,'data':_unavailable_scope_product(scope_id)}
    return {'ok':True,'data':_call(basin_population,zone_id,year)}

@router.get('/basin-evidence-bundle')
def connected_month(zone_id: str = Query('ili-balkhash-full-basin',max_length=64),
                    month: str = Query(...,max_length=7),population_year: int = Query(2020),scope_id: str = DEFAULT_SCOPE):
    if scope_id!=LEGACY_SCOPE:return {'ok':True,'data':_unavailable_scope_product(scope_id)}
    from .basin_evidence_bundle import basin_evidence_bundle
    return {'ok':True,'data':_call(basin_evidence_bundle,zone_id,month,population_year)}

@router.get('/basin-reference')
def reference_features(
    feature_type: Literal['analysis_zone','management_residual','subbasin_l7','subbasin_l12','river_reach','lake_polygon','reservoir_polygon'] | None = None,
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),scope_id: str = DEFAULT_SCOPE,
):
    return _call(lambda: basin_reference(feature_type=feature_type, limit=limit, offset=offset,scope_id=scope_id))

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


class HydropowerPotentialRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    plant_id: str | None = Field(default=None, max_length=256)
    name: str = Field(default='Пользовательский створ ГЭС', max_length=256)
    monthly_inflow_m3_s: list[float] | None = None
    mean_inflow_m3_s: float | None = Field(default=None, gt=0)
    gross_head_m: float | None = Field(default=None, gt=0)
    design_discharge_m3_s: float | None = Field(default=None, gt=0)
    installed_capacity_mw: float | None = Field(default=None, gt=0)
    turbine_type: Literal['pelton', 'francis', 'kaplan'] = 'francis'
    intake_type: Literal['diversion', 'dam_toe'] = 'diversion'
    num_units: int = Field(default=2, ge=1, le=12)
    env_flow_fraction: float = Field(default=0.20, ge=0.0, le=0.80)
    regulatory_min_release_m3_s: float = Field(default=0.0, ge=0.0)
    penstock_length_m: float = Field(default=0.0, ge=0.0)
    penstock_diameter_m: float = Field(default=0.0, ge=0.0)
    num_penstocks: int = Field(default=1, ge=1, le=12)
    regulation_factor: float = Field(default=0.0, ge=0.0, le=0.85)
    reservoir_area_km2: float = Field(default=0.0, ge=0.0)
    reservoir_total_storage_mcm: float = Field(default=0.0, ge=0.0)
    elevation_m: float = Field(default=700.0, ge=-50.0, le=5000.0)
    climate_delta_t_c: float = Field(default=0.0, ge=-5.0, le=8.0)
    climate_precip_pct: float = Field(default=0.0, ge=-60.0, le=60.0)
    discount_rate: float = Field(default=DEFAULT_DISCOUNT_RATE, gt=0.0, le=0.35)
    tariff_kzt_kwh: float = Field(default=DEFAULT_TARIFF_KZT_KWH, gt=0.0)
    include_live_weather: bool = True


@router.get('/hydropower-potential/catalog')
def hydropower_potential_catalog():
    return {'ok': True, 'data': _call(get_plant_catalog)}


@router.get('/hydropower-potential/basin-summary')
def hydropower_potential_basin_summary(
    env_flow_fraction: float = Query(0.20, ge=0.0, le=0.80),
    climate_delta_t_c: float = Query(0.0, ge=-5.0, le=8.0),
    climate_precip_pct: float = Query(0.0, ge=-60.0, le=60.0),
    include_live_weather: bool = Query(True),
):
    return {
        'ok': True,
        'data': _call(
            lambda: basin_hydropower_summary(
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
                include_live_weather=include_live_weather,
            )
        ),
    }


@router.get('/hydropower-potential/plant/{plant_id}')
def hydropower_potential_plant(
    plant_id: str,
    env_flow_fraction: float = Query(0.20, ge=0.0, le=0.80),
    climate_delta_t_c: float = Query(0.0, ge=-5.0, le=8.0),
    climate_precip_pct: float = Query(0.0, ge=-60.0, le=60.0),
    discount_rate: float = Query(DEFAULT_DISCOUNT_RATE, gt=0.0, le=0.35),
    tariff_kzt_kwh: float = Query(DEFAULT_TARIFF_KZT_KWH, gt=0.0),
    include_live_weather: bool = Query(True),
):
    return {
        'ok': True,
        'data': _call(
            lambda: assess_plant_potential(
                plant_id,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
                discount_rate=discount_rate,
                tariff_kzt_kwh=tariff_kzt_kwh,
                include_live_weather=include_live_weather,
            )
        ),
    }


@router.post('/hydropower-potential/calculate')
def hydropower_potential_calculate(request: HydropowerPotentialRequest):
    if request.plant_id:
        return {
            'ok': True,
            'data': _call(
                lambda: assess_plant_potential(
                    request.plant_id or '',
                    env_flow_fraction=request.env_flow_fraction,
                    climate_delta_t_c=request.climate_delta_t_c,
                    climate_precip_pct=request.climate_precip_pct,
                    discount_rate=request.discount_rate,
                    tariff_kzt_kwh=request.tariff_kzt_kwh,
                    include_live_weather=request.include_live_weather,
                )
            ),
        }

    monthly = request.monthly_inflow_m3_s
    if monthly is None:
        if request.mean_inflow_m3_s is None:
            raise HTTPException(400, detail='Provide either plant_id, monthly_inflow_m3_s (12 values), or mean_inflow_m3_s')
        monthly = [float(request.mean_inflow_m3_s)] * 12
    if request.gross_head_m is None or request.design_discharge_m3_s is None or request.installed_capacity_mw is None:
        raise HTTPException(400, detail='gross_head_m, design_discharge_m3_s, and installed_capacity_mw are required for custom calculation')

    return {
        'ok': True,
        'data': _call(
            lambda: calculate_hydropower_potential(
                name=request.name,
                monthly_inflow_m3_s=monthly,
                gross_head_m=float(request.gross_head_m),
                design_discharge_m3_s=float(request.design_discharge_m3_s),
                installed_capacity_mw=float(request.installed_capacity_mw),
                turbine_type=request.turbine_type,
                intake_type=request.intake_type,
                num_units=request.num_units,
                env_flow_fraction=request.env_flow_fraction,
                regulatory_min_release_m3_s=request.regulatory_min_release_m3_s,
                penstock_length_m=request.penstock_length_m,
                penstock_diameter_m=request.penstock_diameter_m,
                num_penstocks=request.num_penstocks,
                regulation_factor=request.regulation_factor,
                reservoir_area_km2=request.reservoir_area_km2,
                reservoir_total_storage_mcm=request.reservoir_total_storage_mcm,
                elevation_m=request.elevation_m,
                climate_delta_t_c=request.climate_delta_t_c,
                climate_precip_pct=request.climate_precip_pct,
                discount_rate=request.discount_rate,
                tariff_kzt_kwh=request.tariff_kzt_kwh,
                include_live_weather=False,
            )
        ),
    }

@router.post('/impacts')
def impacts(request: ScenarioRequest):
    return _scenario(request, assess_impacts)

@router.get('/normalization')
def normalization():
    return {'ok': True, 'data': _call(normalization_audit)}


@router.get('/hydropower-potential/optimize/basin')
def hydropower_optimize_basin(
    water_priority: float = Query(0.15, ge=0.0, le=1.0),
    strict_zero_extra_evap: bool = Query(False),
    budget_mln_usd: float = Query(200.0, ge=0.0, le=2000.0),
    max_lcoe_usd_kwh: float = Query(0.095, gt=0.01, le=0.30),
    max_extra_evap_mcm: float = Query(20.0, ge=0.0, le=200.0),
    env_flow_fraction: float = Query(0.20, ge=0.0, le=0.80),
    climate_delta_t_c: float = Query(0.0, ge=-5.0, le=8.0),
    climate_precip_pct: float = Query(0.0, ge=-60.0, le=60.0),
):
    return {
        'ok': True,
        'data': _call(
            lambda: full_basin_optimization_report(
                water_priority=water_priority,
                strict_zero_extra_evap=strict_zero_extra_evap,
                budget_mln_usd=budget_mln_usd,
                max_lcoe_usd_kwh=max_lcoe_usd_kwh,
                max_extra_evap_mcm=max_extra_evap_mcm,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
            )
        ),
    }


@router.get('/hydropower-potential/optimize/reservoir/{plant_id}')
def hydropower_optimize_reservoir(
    plant_id: str,
    water_priority: float = Query(0.15, ge=0.0, le=1.0),
    strict_zero_extra_evap: bool = Query(False),
    env_flow_fraction: float = Query(0.20, ge=0.0, le=0.80),
    climate_delta_t_c: float = Query(0.0, ge=-5.0, le=8.0),
    climate_precip_pct: float = Query(0.0, ge=-60.0, le=60.0),
    include_pareto: bool = Query(True),
):
    return {
        'ok': True,
        'data': _call(
            lambda: optimize_reservoir_dispatch(
                plant_id,
                water_priority=water_priority,
                strict_zero_extra_evap=strict_zero_extra_evap,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
                include_pareto=include_pareto,
            )
        ),
    }


@router.get('/hydropower-potential/optimize/portfolio')
def hydropower_optimize_portfolio(
    budget_mln_usd: float = Query(200.0, ge=0.0, le=2000.0),
    max_lcoe_usd_kwh: float = Query(0.095, gt=0.01, le=0.30),
    max_extra_evap_mcm: float = Query(20.0, ge=0.0, le=200.0),
    include_budget_curve: bool = Query(True),
):
    return {
        'ok': True,
        'data': _call(
            lambda: optimize_basin_portfolio_milp(
                budget_mln_usd=budget_mln_usd,
                max_lcoe_usd_kwh=max_lcoe_usd_kwh,
                max_extra_evap_mcm=max_extra_evap_mcm,
                include_budget_curve=include_budget_curve,
            )
        ),
    }


@router.get('/hydropower-potential/optimize/robust/{plant_id}')
def hydropower_optimize_robust(
    plant_id: str,
    water_priority: float = Query(0.20, ge=0.0, le=1.0),
    strict_zero_extra_evap: bool = Query(False),
    env_flow_fraction: float = Query(0.20, ge=0.0, le=0.80),
):
    return {
        'ok': True,
        'data': _call(
            lambda: optimize_robust_multiyear_dispatch(
                plant_id,
                water_priority=water_priority,
                strict_zero_extra_evap=strict_zero_extra_evap,
                env_flow_fraction=env_flow_fraction,
            )
        ),
    }

@router.get('/national-context')
def context():
    return {'ok': True, 'data': _call(national_context)}
