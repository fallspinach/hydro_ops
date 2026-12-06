"""Publication gates must fail before creating any production directory."""
import json
import runpy
from pathlib import Path

import pytest


def test_rejects_failed_audit(tmp_path):
    promote = runpy.run_path(str(Path(__file__).parents[1] / 'bin/promote_basin_grid_history.py'))['promote']
    campaign = tmp_path / 'campaign'
    campaign.mkdir()
    (campaign / 'assembly-audit.json').write_text(json.dumps({'status': 'blocked', 'errors': ['gap']}))
    (campaign / 'plan.json').write_text('{}')
    with pytest.raises(ValueError, match='not passed'):
        promote(tmp_path, campaign, execute=True)
    assert not (tmp_path / 'timeseries').exists()


def test_handoff_requires_contiguous_accepted_retro():
    check = runpy.run_path(str(Path(__file__).parents[1] / 'bin/promote_basin_grid_history.py'))['validate_handoff']
    previous = {'daily_start': '2026-04-17'}
    current = {'stream': 'nrt', 'daily_start': '2026-04-18', 'basin_ids': ['A'], 'source_geometry_sha256': 'x'}
    retro = {**current, 'stream': 'retro', 'status': 'accepted', 'daily_start': '1979-01-02', 'daily_end': '2026-04-17'}
    check(previous, current, retro)
    retro['daily_end'] = '2026-04-16'
    with pytest.raises(ValueError, match='handoff'):
        check(previous, current, retro)
