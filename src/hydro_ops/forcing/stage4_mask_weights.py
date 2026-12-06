"""Read-only bank of conservative weights keyed by exact source masks."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


def identity(path):
    path = Path(path).resolve()
    stat = path.stat()
    return [str(path), stat.st_ino, stat.st_size, stat.st_mtime_ns]


def mask_key(mask):
    mask = np.asarray(mask, dtype=bool)
    digest = hashlib.sha256(str(mask.shape).encode()+np.packbits(mask.ravel()).tobytes())
    return digest.hexdigest()


def valid_mask(values):
    values = np.ma.asarray(values)
    return ~np.ma.getmaskarray(values) & np.isfinite(values.filled(np.nan))


def context(weights, target, executable):
    version = subprocess.run([executable, '--version'], check=True, capture_output=True, text=True)
    return {'base_weights': identity(weights), 'target': identity(target),
            'cdo_version': (version.stdout+version.stderr).splitlines()[0],
            'remap_environment': {k: v for k, v in os.environ.items()
                                  if k.startswith(('CDO_', 'REMAP_'))}}


def remap_with_bank(command, native, bank_path, weights, target):
    """Group exact known masks, retain ordinary remapping for unregistered masks."""
    tick = time.monotonic()
    bank = json.loads(Path(bank_path).read_text())
    if bank.get('status') != 'ready' or bank['context'] != context(weights, target, command[0]):
        raise ValueError('Mask-weight bank context changed')
    groups = {}
    with Dataset(native) as data:
        for i in range(data['precipitation_depth'].shape[0]):
            mask = valid_mask(data['precipitation_depth'][i])
            key = mask_key(mask)
            group = key if key in bank['masks'] else 'fallback'
            groups.setdefault(group, []).append(i+1)
    outputs, records = [], []
    for index, (key, steps) in enumerate(groups.items()):
        output = Path(native).with_name(f'{Path(native).stem}.mask-{index}.nc')
        selected = list(command)
        if key != 'fallback':
            entry = bank['masks'][key]
            path = Path(entry['weights'][0])
            if identity(path) != entry['weights']:
                raise ValueError('Mask weights changed')
            selected[2] = f'remap,{target},{path}'
        selected.insert(-2, '-seltimestep,'+','.join(map(str, steps)))
        selected[-1] = str(output)
        begin = time.monotonic()
        result = subprocess.run(selected, check=True, capture_output=True, text=True)
        records.append({'mask': key, 'hours': len(steps), 'seconds': time.monotonic()-begin,
                        'diagnostics': result.stdout+result.stderr})
        outputs.append(output)
    if len(outputs) == 1:
        outputs[0].replace(command[-1])
    else:
        subprocess.run([command[0], '-O', 'mergetime', *map(str, outputs), command[-1]],
                       check=True, capture_output=True, text=True)
        for output in outputs:
            output.unlink()
    return {'seconds': time.monotonic()-tick, 'groups': records}
