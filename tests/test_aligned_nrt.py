from datetime import date

import pytest

from hydro_ops.forcing.aligned_nrt import candidate_reusable, dependencies, snapshot


def test_context_includes_temperature_halo_and_rain_successor(tmp_path):
    baselines, targets = dependencies(tmp_path, tmp_path/'baseline', date(2026, 11, 22), 1)
    assert len(baselines) == 7
    assert baselines[0].name == '20261119.LDASIN_DOMAIN1'
    assert baselines[-1].name == '20261125.LDASIN_DOMAIN1'
    assert len(targets) == 14
    assert {p.name for p in targets if '/ppt/' in str(p)} == {
        'prism_ppt_us_25m_20261122.nc', 'prism_ppt_us_25m_20261123.nc'}
    assert any(p.name == 'prism_tmin_us_25m_20261120.nc' for p in targets)
    assert any(p.name == 'prism_tmax_us_25m_20261125.nc' for p in targets)


def test_reuse_requires_unchanged_inputs_and_outputs(tmp_path):
    source, output = tmp_path/'source', tmp_path/'output'
    source.write_text('target v1'); output.write_text('candidate')
    signature = {'inputs': snapshot([source])}
    record = {'status': 'candidate_ready', 'signature': signature, 'outputs': snapshot([output])}
    assert candidate_reusable(record, signature)
    source.write_text('revised target v2')
    assert not candidate_reusable(record, {'inputs': snapshot([source])})
    output.write_text('corrupt')
    assert not candidate_reusable(record, signature)


def test_missing_halo_fails_before_processing(tmp_path):
    with pytest.raises(ValueError, match='Missing aligned NRT dependencies'):
        snapshot([tmp_path/'absent'])


def test_frozen_prism_snapshot_routes_all_targets(tmp_path):
    _, targets = dependencies(tmp_path, tmp_path/'baseline', date(2026, 11, 22), 2,
                              prism_root=tmp_path/'frozen')
    assert len(targets) == 17
    assert all(p.is_relative_to(tmp_path/'frozen') for p in targets)
