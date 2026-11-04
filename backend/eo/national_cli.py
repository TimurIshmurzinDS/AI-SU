"""Explicit admin/console workflow; never called implicitly by chat reads."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .national_registry import load_national_registry
from .national_campaign import (plan_campaign,save_campaign,run_campaign,campaign_status,
                                 cancel_campaign,publish_campaign)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Bounded national EO campaign (computed, not independently validated)')
    commands = parser.add_subparsers(dest='command',required=True)
    catalog = commands.add_parser('catalog')
    catalog.add_argument('--registry',type=Path,required=True)
    planner = commands.add_parser('plan')
    planner.add_argument('--registry',type=Path,required=True)
    planner.add_argument('--entity-id',action='append',required=True)
    planner.add_argument('--start',required=True)
    planner.add_argument('--end',required=True)
    planner.add_argument('--root',type=Path,required=True)
    planner.add_argument('--max-output-gb',type=float,default=4)
    planner.add_argument('--resolution-m',type=int,default=10)
    planner.add_argument('--tile-pixels',type=int,default=600)
    for name in ('run','status','cancel','publish'):
        command = commands.add_parser(name)
        command.add_argument('campaign',type=Path)
        if name == 'run':
            command.add_argument('--max-tiles',type=int,default=20)
            command.add_argument('--workers',type=int,default=1)
            command.add_argument('--resume-cancelled',action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.command == 'catalog':
            registry = load_national_registry(args.registry)
            result = {'registry_sha256':registry['payload_sha256'],
                'records':[{k:row[k] for k in ('entity_id','label','aliases','resolution_suitability')}
                           for row in registry['records']], 'processing_jobs_started':0}
        elif args.command == 'plan':
            if not 0 < args.max_output_gb <= 4: raise ValueError('NATIONAL_CAMPAIGN_OUTPUT_BUDGET_INVALID')
            plan = plan_campaign(load_national_registry(args.registry),entity_ids=args.entity_id,
                start=args.start,end=args.end,max_output_bytes=int(args.max_output_gb*1_000_000_000),
                resolution_m=args.resolution_m,tile_pixels=args.tile_pixels)
            path = save_campaign(plan,args.root)
            result = campaign_status(path) | {'campaign':str(path.resolve()),'processing_jobs_started':0,
                'estimated_output_bytes':plan['estimated_output_bytes'],'disk_accounting':plan['disk_accounting']}
        elif args.command == 'run':
            result = run_campaign(args.campaign,max_tiles=args.max_tiles,workers=args.workers,
                                  resume_cancelled=args.resume_cancelled)
        else:
            result = {'status':campaign_status,'cancel':cancel_campaign,'publish':publish_campaign}[args.command](args.campaign)
        # JSON escapes keep Kazakh labels portable even on legacy Windows/ASCII terminals.
        print(json.dumps(result,ensure_ascii=True,allow_nan=False))
        return 0
    except (ValueError,OSError) as exc:
        # Do not print provider exception texts, paths or configured credentials.
        code = str(exc) if isinstance(exc,ValueError) and str(exc).startswith(('NATIONAL_','ARCHIVE_')) else type(exc).__name__
        print(json.dumps({'state':'ERROR','error':code}),file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
