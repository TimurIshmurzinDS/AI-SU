import importlib.util
from pathlib import Path
import hashlib
import pytest

spec=importlib.util.spec_from_file_location('closure',Path(__file__).parents[1]/'scripts/acquire_kazhydromet_archive_closure.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_cached_pdf_requires_content_and_sha(tmp_path):
    p=tmp_path/'a.pdf';p.write_bytes(b'%PDF-1.7\nreal source bytes')
    sha=hashlib.sha256(p.read_bytes()).hexdigest()
    assert m.checked_pdf(p,sha)==sha
    with pytest.raises(ValueError):m.checked_pdf(p,'0'*64)
    p.write_bytes(b'<html>login</html>')
    with pytest.raises(ValueError):m.checked_pdf(p)
