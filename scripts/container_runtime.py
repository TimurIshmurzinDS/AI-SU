"""Initialize writable targets hidden by persistent Docker volume mounts."""
import os
from pathlib import Path

def prepare_storage(root):
    root=Path(root)
    for directory in ('artifacts','forecast','parser','eo','derived_gis'):
        (root/directory).mkdir(parents=True,exist_ok=True)

if __name__=='__main__':
    prepare_storage(os.environ.get('AI_SU_DATA_ROOT','/var/lib/ai-su'))
