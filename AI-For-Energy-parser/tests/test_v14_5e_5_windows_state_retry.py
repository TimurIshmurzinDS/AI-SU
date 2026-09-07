from __future__ import annotations

import inspect
from pathlib import Path

from src.backfill import state as state_module


def test_state_save_contains_windows_retry():
    source = inspect.getsource(state_module)
    assert 'V14.5E.5 WINDOWS ATOMIC REPLACE RETRY' in source
    assert 'except PermissionError as exc' in source
    assert 'time.sleep(0.1 * (attempt + 1))' in source


def test_state_module_imports_time():
    source = Path(state_module.__file__).read_text(encoding='utf-8')
    assert 'import time' in source
