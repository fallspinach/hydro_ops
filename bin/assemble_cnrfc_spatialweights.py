"""Consolidate all-basin weight shards; coverage exceptions remain explicit."""
import json
import sys
from pathlib import Path

import numpy as np

from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    campaign = Path(sys.argv[1])
    root = Path(__file__).resolve().parents[1]
    original = json.loads((root/'nwm/work/basin-runoff-audit/5341771/report.json').read_text())
    basins, rows, reaches, fractions, reference = {}, [], [], [], None
    for index in range(16):
        folder = campaign/'shards'/str(index)
        report = json.loads((folder/'report.json').read_text())
        if report['status'] != 'weights_complete_requires_review':
            raise ValueError(f'Incomplete shard {index}')
        if report['source_sha256'] != original['source_sha256']:
            raise ValueError('Changed source geometry')
        identity = (report['source_sha256'], report['spatialweights_sha256'], report['geolocation'])
        if reference is not None and identity != reference:
            raise ValueError('Inconsistent shard inputs')
        reference = identity
        path = folder/'basin_reach_weights.npz'
        if digest(path) != report['weights_sha256']:
            raise ValueError('Weight checksum mismatch')
        with np.load(path) as data:
            names, ids, values = data['basin_id'], data['feature_id'], data['fractions']
            if list(names) != report['expected_basins'] or set(names) != set(report['basins']):
                raise ValueError('Shard basin mismatch')
            if not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
                raise ValueError('Invalid fractions')
            for i, name in enumerate(names):
                if name in basins:
                    raise ValueError('Duplicate basin')
                basins[str(name)] = report['basins'][str(name)]
                selected = values[i] > 0
                rows.extend([str(name)]*int(selected.sum()))
                reaches.extend(ids[selected].tolist())
                fractions.extend(values[i, selected].tolist())
    if set(basins) != set(original['basins']):
        raise ValueError('Missing/unexpected basins')
    destination = campaign/'basin_reach_weights_sparse.npz'
    if destination.exists():
        raise FileExistsError(destination)
    temporary = destination.with_suffix('.partial.npz')
    np.savez_compressed(temporary, basin_id=np.asarray(rows), feature_id=np.asarray(reaches, dtype=np.int64),
                        fraction=np.asarray(fractions, dtype=np.float64))
    temporary.replace(destination)
    atomic_json(campaign/'report.json', {
        'status': 'all_basins_weights_complete_requires_review', 'production_modified': False,
        'source_sha256': reference[0], 'spatialweights_sha256': reference[1], 'geolocation': reference[2],
        'basins': basins, 'basin_count': len(basins), 'nonzero_pairs': len(rows),
        'weights_sha256': digest(destination),
        'coverage_below_99_percent': [b for b,v in basins.items() if v['grid_mapped_area_fraction_estimate'] < .99],
        'incomplete_catchment_basins': [b for b,v in basins.items() if v['selected_incomplete_catchments']],
        'method': report['method'], 'approximation': report['approximation'],
        'full_history_extraction_started': False})
    print(campaign, len(basins), 'basins', len(rows), 'nonzero weights', flush=True)


if __name__ == '__main__':
    main()
