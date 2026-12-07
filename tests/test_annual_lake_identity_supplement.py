import importlib.util
from pathlib import Path
ROOT=Path(__file__).parents[1]
spec=importlib.util.spec_from_file_location('binding',ROOT/'scripts/bind_annual_lake_mean_identities.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def test_reviewed_exact_variants_only_and_sector_retained():
    assert module.reviewed_identity('оз. Балкаш (Балхаш)')=='ent_574a2e7e7c6d589ea0162d407a844559'
    assert module.reviewed_identity('вдхр. Капшагай (2010 г.)')=='ent_4396a0356666577bab41322f0db38c0a'
    assert module.reviewed_identity('оз. Балкаш неизвестное') is None
    assert module.reviewed_identity('14911') is None
