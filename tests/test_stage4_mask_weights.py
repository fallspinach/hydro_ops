import json
from types import SimpleNamespace

import numpy as np
import pytest
from netCDF4 import Dataset

from hydro_ops.forcing import stage4_mask_weights as m


def test_equal_counts_different_masks_and_shapes():
    a = np.array([[True, False], [False, True]])
    assert m.mask_key(a) != m.mask_key(~a)
    assert m.mask_key(a) != m.mask_key(a.reshape(1, 4))
    np.testing.assert_array_equal(m.valid_mask(np.ma.array([[1., 2., np.nan]], mask=[[0, 1, 0]])),
                                  [[True, False, False]])


def test_groups_known_masks_and_falls_back(tmp_path, monkeypatch):
    native = tmp_path/'native.nc'
    with Dataset(native, 'w') as ds:
        ds.createDimension('time', 3)
        ds.createDimension('y', 1)
        ds.createDimension('x', 2)
        v = ds.createVariable('precipitation_depth', 'f4', ('time', 'y', 'x'), fill_value=-99.)
        v[:] = [[[1., -99.]], [[-99., 1.]], [[2., -99.]]]
    weights = tmp_path/'weights.nc'
    weights.write_bytes(b'weights')
    bank = tmp_path/'bank.json'
    key = m.mask_key([[True, False]])
    bank.write_text(json.dumps({'status': 'ready', 'context': {},
        'masks': {key: {'weights': m.identity(weights)}}}))
    monkeypatch.setattr(m, 'context', lambda *args: {})
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        from pathlib import Path
        Path(command[-1]).write_bytes(b'output')
        return SimpleNamespace(stdout='', stderr='')

    monkeypatch.setattr(m.subprocess, 'run', run)
    cmd = ['cdo', '-O', 'remap,target,original', '-setgrid,grid', str(native), str(tmp_path/'out.nc')]
    result = m.remap_with_bank(cmd, native, bank, weights, 'target')
    assert [r['hours'] for r in result['groups']] == [2, 1]
    assert result['groups'][1]['mask'] == 'fallback'
    assert '-seltimestep,1,3' in calls[0]
    assert str(weights) in calls[0][2]
    assert calls[1][2] == cmd[2]
    assert calls[2][2] == 'mergetime'
    weights.write_bytes(b'changed')
    with pytest.raises(ValueError, match='weights changed'):
        m.remap_with_bank(cmd, native, bank, weights, 'target')
