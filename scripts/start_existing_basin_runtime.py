"""Validate and launch app only against configured existing host databases.

Uses existing credentials without printing them or writing another secret file.
No database containers or volumes are created, deleted, migrated or restored.
"""
import os,subprocess
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

ROOT=Path(__file__).resolve().parents[1]

def main():
    environment={**os.environ,**{k:v for k,v in dotenv_values(ROOT/'.env').items() if v is not None}}
    for key in ('DATABASE_URL','DWH_DATABASE_URL'):
        url=make_url(environment[key])
        if url.host not in ('localhost','127.0.0.1','::1'):raise ValueError('Expected configured local database host')
        environment['RUNTIME_'+key]=url.set(host='host.docker.internal').render_as_string(hide_password=False)
    command=['docker','compose','-f','compose.basin-runtime.yml']
    subprocess.run(command+['run','--rm','--no-deps','app','python','-m','scripts.validate_existing_runtime'],cwd=ROOT,env=environment,check=True)
    subprocess.run(command+['up','-d','--no-deps','app'],cwd=ROOT,env=environment,check=True)

if __name__=='__main__':main()
