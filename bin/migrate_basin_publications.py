"""Migrate audited Retro/NRT basin collections under their publication locks."""
import fcntl
import json
from pathlib import Path

from hydro_ops.atomic_collection import migrate_directory
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root = Path(__file__).resolve().parents[1]
    report = {'status': 'running', 'collections': {}}
    path = root/'timeseries/status/publication-layout-migration.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    for stream in ('retro', 'nrt'):
        directory = root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins'
        with (root/f'timeseries/work/cnrfc-{stream}-forecast-basins.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            manifest = json.loads((directory/'manifest.json').read_text())
            if manifest['status'] != 'accepted':
                raise ValueError('Unaccepted publication')
            for file in manifest['files']:
                if digest(root/file['path']) != file['sha256']:
                    raise ValueError('Publication checksum mismatch')
            original_hash = digest(directory/'manifest.json')
            report['collections'][stream] = {'status': 'switching'}
            atomic_json(path, report)
            version = migrate_directory(directory)
            assert digest(directory/'manifest.json') == original_hash
            report['collections'][stream] = {'status': 'complete', 'retained_directory': str(version.relative_to(root)),
                                             'manifest_sha256': original_hash}
            atomic_json(path, report)
    report['status'] = 'complete'
    atomic_json(path, report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
