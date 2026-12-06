import json
from datetime import date

import pytest

from hydro_ops.forcing.aligned_nrt import dependencies
from hydro_ops.forcing.monthly_retro import stable_dependencies


def test_month_boundary_requires_stable_thermal_halo(tmp_path):
    baseline = tmp_path/'baseline'
    start = date(2026, 4, 30)
    baselines, targets = dependencies(tmp_path, baseline, start, 1)
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'grid')
        path.with_suffix('.release.json').write_text(json.dumps({'grid_count': 8}))
    assert stable_dependencies(tmp_path, baseline, start, 1) == (baselines, targets)
    assert baselines[0].name.startswith('20260427')
    assert baselines[-1].name.startswith('20260503')
    halo = next(p for p in targets if 'tmin' in p.name and '20260503' in p.name)
    halo.with_suffix('.release.json').write_text(json.dumps({'grid_count': 7}))
    with pytest.raises(ValueError, match='Stable PRISM context unavailable'):
        stable_dependencies(tmp_path, baseline, start, 1)
    halo.with_suffix('.release.json').unlink()
    with pytest.raises(ValueError, match='Stable PRISM context unavailable'):
        stable_dependencies(tmp_path, baseline, start, 1)
