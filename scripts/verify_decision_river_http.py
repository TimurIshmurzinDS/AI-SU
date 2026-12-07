"""Opt-in local authenticated regression for the reported river-statistics request."""
import argparse
import hashlib
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--base-url',default='http://localhost:8002')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--question',default='дай оценку по водной статистике реки Иле')
    parser.add_argument('--expected-year',type=int)
    args=parser.parse_args()
    if urlparse(args.base_url).hostname not in {'localhost','127.0.0.1','::1'}:
        raise ValueError('Local verification only')
    args.output.mkdir(parents=True,exist_ok=True)
    if (args.output/'live-http-verification.json').exists():
        raise ValueError('Choose a new verification directory; preserve receipts')
    email=f'decision-verification-{uuid.uuid4()}@example.com'
    password=f'Verify-{uuid.uuid4()}-aA1!'
    with httpx.Client(base_url=args.base_url,timeout=600.0) as client:
        register=client.post('/api/auth/register',json={'email':email,'password':password,'full_name':'Local Decision Agent regression fixture'})
        assert register.status_code==201, f'registration status {register.status_code}'
        assert register.json()['role']=='user'
        login=client.post('/api/auth/login',json={'email':email,'password':password})
        assert login.status_code==200, f'login status {login.status_code}'
        client.headers['Authorization']='Bearer '+login.json()['access_token']
        question=args.question
        started=time.monotonic()
        result=client.post('/api/agent-hub/decision',json={'question':question,'model_provider':'ai_su_local'})
        elapsed=time.monotonic()-started
        assert result.status_code==200, f'decision status {result.status_code}'
        report=result.json()
        raw=json.dumps(report,ensure_ascii=False,indent=2).encode('utf8')
        path=args.output/'response.json';path.write_bytes(raw)
        assert report['status']=='completed'
        data=report['content_json']
        assert data['question']==question
        assert data['decision_state'] in {'ANSWER','PARTIAL'}
        assert 'DATASET_PROFILE' not in json.dumps(data.get('demand'))
        assert data.get('evidence'), 'Expected actual scoped evidence'
        assert not data.get('pipeline_metadata',{}).get('error_class')
        assert data['demand']['intent']=='RIVER_WATER_STATISTICS'
        evidence=data['evidence']
        assert evidence['river']['entity_id']=='ent_b4e4255bf6645527b05a0e2871dc4520'
        assert evidence['stations'] and evidence['annual_statistics']
        assert len(evidence['stations'])==7, 'Expected the seven source-linked Ile posts, not the basin inventory'
        if args.expected_year is not None:
            assert {int(r['year']) for r in evidence['annual_statistics']}=={args.expected_year}
        assert {r['parameter_name'] for r in evidence['annual_statistics']} >= {'discharge','water_level'}
        synthesis=data['pipeline_metadata']['synthesis']
        assert synthesis['provider_effective']=='ai_su_local'
        assert synthesis['presented'] and synthesis['validated'], 'AI-Su narrative was not accepted'
        receipt={'status':'AUTHENTICATED_HTTP_VERIFIED','base_url':args.base_url,
                 'role':'user','report_id':report['id'],'question':question,'elapsed_seconds':elapsed,
                 'response_path':str(path),'response_sha256':hashlib.sha256(raw).hexdigest(),
                 'decision_state':data['decision_state'],'auth':'ordinary registration/login; credentials only in process memory',
                 'canonical_river_id':evidence['river']['entity_id'],'station_count':len(evidence['stations']),
                 'local_synthesis_validated':True,
                 'scope_note':'Response persisted for independent scientific inspection; no global catalog fallback.'}
        (args.output/'live-http-verification.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
        print(json.dumps({'status':receipt['status'],'report_id':report['id'],'output':str(args.output)}))


if __name__=='__main__':main()
