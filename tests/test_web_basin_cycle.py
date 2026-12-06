import json

import pytest

from hydro_ops.web.basin_cycle import MANIFESTS, inputs, run
from hydro_ops.web.globus_transfer import digest
from hydro_ops.web.publication import destination_key


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def test_exact_extraction_and_all_companions_required(tmp_path):
    root = tmp_path
    for stream in ('retro', 'nrt'):
        folder = root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins'
        for name in MANIFESTS:
            write(folder/name, {'status': 'accepted', 'basin_ids': ['A'], 'daily_end': '2026-12-03'})
    nrt = root/'timeseries/outputs/cnrfc/nrt/forecast_basins'
    receipt = root/'timeseries/work/cnrfc-combined-12/cycle.json'
    data = {'job_id': '12', 'status': 'published', 'routing': {'status': 'audit_passed'},
            'hourly_forcing': {'status': 'unchanged'}, 'published_directory': str(nrt.relative_to(root)),
            'published_manifests': {n: digest(nrt/n) for n in MANIFESTS}, 'daily_end': '2026-12-03'}
    write(receipt, data)
    for name in ('timeseries/static/cnrfc/forecast_basins/fcst_points.csv',
                 'timeseries/static/cnrfc/forecast_basins/basins.gpkg',
                 'src/hydro_ops/web/basin_pilot.py', 'src/hydro_ops/web/basin_geometry.py'):
        write(root/name, {})
    assert inputs(root, receipt)[1:] == (['A'], '2026-12-03')
    write(nrt/'routing-manifest.json', {'status': 'accepted', 'revision': 2})
    with pytest.raises(ValueError, match='manifests changed'):
        inputs(root, receipt)
    data['status'] = 'failed'; write(receipt, data)
    with pytest.raises(ValueError, match='Exact successful'):
        inputs(root, receipt)


def test_unchanged_skips_build_and_transfer_and_can_activate(tmp_path, monkeypatch):
    root = tmp_path
    settings = {'enabled': False, 'mode': 'publish'}
    config = {'production_enabled': True, 'destination_collection_id': 'dest', 'destination_root': '/basins', 'public_base_url': 'https://example.org/basins/'}
    write(root/'config/web_basins_daily.json', settings)
    write(root/'config/web_globus_basins.json', config)
    write(root/'web/status/basins/accepted.json', {'source_pins': {'a': 'b'}, 'deployment_plan': 'plan'})
    write(root/'web/status/deployments'/destination_key(config)/'accepted.json', {'plan': 'plan'})
    monkeypatch.setattr('hydro_ops.web.basin_cycle.inputs', lambda *a: ({'a': 'b'}, ['A'], '2026-12-03'))
    def forbidden(*args, **kwargs):
        raise AssertionError('Unchanged archive must not rebuild or transfer')
    monkeypatch.setattr('hydro_ops.web.basin_cycle.build', forbidden)
    monkeypatch.setattr('hydro_ops.web.basin_cycle.transfer_client', forbidden)
    result = run(root, root/'receipt', root/'web/work/repeat', publish=True, activate=True)
    assert result['status'] == 'unchanged' and result['remote_writes'] is False
    assert json.loads((root/'config/web_basins_daily.json').read_text())['enabled'] is True
