"""Apply the reviewed additive mapping, preserving source facts."""
from pathlib import Path
import sys
import json

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.analytics.service import engine
from backend.analytics.reviewed_attribution import apply_reviewed_corrections
from scripts.export_assessment_evidence import atomic_json

if __name__=='__main__':
    eng=engine()
    try: result=apply_reviewed_corrections(eng)
    finally: eng.dispose()
    atomic_json(ROOT/'docs/reports/2026-11-04-baskan-attribution-application.json',result)
    print(json.dumps(result))
