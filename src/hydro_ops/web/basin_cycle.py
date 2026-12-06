"""Receipt-gated basin CSV publication using the shared ordered Globus deployer."""
import json
import time
from pathlib import Path

import requests

from .basin_pilot import build
from .globus_transfer import atomic_json, digest, lock, transfer_client
from .publication import advance, destination_key, prepare, validate_inventory

MANIFESTS = ('manifest.json', 'routing-manifest.json', 'hourly-forcing-manifest.json')


def read(path):
    return json.loads(Path(path).read_text())


def inputs(root, extraction):
    """Require the exact accepted combined archive, not just SLURM success."""
    extraction = extraction.resolve()
    extraction.relative_to(root/'timeseries/work')
    report = read(extraction)
    if (report.get('status') not in ('published', 'unchanged')
            or report.get('routing', {}).get('status') not in ('audit_passed', 'unchanged')
            or report.get('hourly_forcing', {}).get('status') not in ('audit_passed', 'unchanged')
            or extraction.parent.name != 'cnrfc-combined-'+str(report.get('job_id'))):
        raise ValueError('Exact successful combined extraction receipt required')
    nrt = root/'timeseries/outputs/cnrfc/nrt/forecast_basins'
    if nrt.resolve() != (root/report['published_directory']).resolve():
        raise ValueError('Extraction archive has been superseded')
    if report['published_manifests'] != {n: digest(nrt/n) for n in MANIFESTS}:
        raise ValueError('Extraction manifests changed')
    pins = {}
    ids = None
    for stream in ('retro', 'nrt'):
        folder = root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins'
        manifest = read(folder/'manifest.json')
        if ids is not None and set(ids) != set(manifest['basin_ids']):
            raise ValueError('Retro/NRT basin membership differs')
        ids = manifest['basin_ids']
        for name in MANIFESTS:
            path = folder/name
            if read(path).get('status') != 'accepted':
                raise ValueError('Unaccepted basin archive')
            pins[str(path.relative_to(root))] = digest(path)
    if read(nrt/'manifest.json')['daily_end'] != report['daily_end']:
        raise ValueError('Extraction coverage mismatch')
    for name in ('timeseries/static/cnrfc/forecast_basins/fcst_points.csv',
                 'timeseries/static/cnrfc/forecast_basins/basins.gpkg',
                 'src/hydro_ops/web/basin_pilot.py', 'src/hydro_ops/web/basin_geometry.py'):
        pins[name] = digest(root/name)
    return pins, sorted(ids), report['daily_end']


def release_inventory(folder):
    accepted = read(folder/'acceptance.json')
    if accepted.get('status') != 'passed':
        raise ValueError('Accepted export required')
    rows = []
    for row in accepted['files']:
        rows.append({**row, 'role': 'catalog' if row['path']=='catalog.json' else
                     'payload' if row['path'].endswith(('.csv.gz', '.geojson')) else 'metadata'})
    path = folder/'acceptance.json'
    rows.append({'path': path.name, 'sha256': digest(path), 'bytes': path.stat().st_size, 'role': 'metadata'})
    result = {'schema': 'hydro_ops_publication_inventory_v1', 'files': rows,
              'acceptance_sha256': digest(path)}
    validate_inventory(result)
    return result


def run(root, extraction, work, *, publish=False, activate=False, timeout=2700):
    root, work = Path(root).resolve(), Path(work).resolve()
    work.relative_to(root/'web/work')
    work.mkdir(parents=True, exist_ok=True)
    control = root/'web/status/basins'
    control.mkdir(parents=True, exist_ok=True)
    settings_path = root/'config/web_basins_daily.json'
    settings = read(settings_path)
    config_path = root/'config/web_globus_basins.json'
    config = read(config_path)
    if publish and (settings['mode'] != 'publish' or not config['production_enabled']):
        raise ValueError('Live basin publication disabled')
    if activate and (not publish or settings['enabled']):
        raise ValueError('Activation requires an explicitly published commissioning run')
    report = {'status': 'running', 'extraction_report': str(extraction), 'remote_writes': False}
    with lock(control/'cycle.lock'):
        try:
            pins, basins, end = inputs(root, extraction)
            report.update(source_pins=pins, daily_end=end, basins=len(basins))
            previous = read(control/'accepted.json') if (control/'accepted.json').exists() else None
            dest = root/'web/status/deployments'/destination_key(config)/'accepted.json'
            remote = read(dest) if dest.exists() else None
            if (previous and previous['source_pins']==pins and remote
                    and previous.get('deployment_plan')==remote.get('plan')):
                report.update(status='unchanged', deployment_plan=previous['deployment_plan'])
            else:
                snapshot = work/'inputs.json'
                if snapshot.exists() and read(snapshot) != pins:
                    raise ValueError('Inputs changed; use a new work directory')
                atomic_json(snapshot, pins)
                release = 'cnrfc-basins-'+'-'.join(work.relative_to(root/'web/work').parts)
                output = root/'web/publications/timeseries'/release
                if not (output/'acceptance.json').exists():
                    if output.exists():
                        raise ValueError('Incomplete export; inspect before using a fresh work directory')
                    build(root, output, basins, end=end, operational=True)
                if inputs(root, extraction)[0] != pins:
                    raise ValueError('Archive changed during export')
                deployment = work/'deployment.json'
                if deployment.exists():
                    plan = root/read(deployment)['plan']
                else:
                    plan = prepare(root, output, release_inventory(output), config, incremental=True)
                    atomic_json(deployment, {'plan': str(plan.relative_to(root))})
                report.update(status='planned', deployment_plan=str(plan.relative_to(root)))
                atomic_json(work/'report.json', report)
                if publish:
                    deadline = time.monotonic()+timeout
                    with requests.Session() as session:
                        while time.monotonic()<deadline:
                            if read(config_path)!=config or read(settings_path)!=settings:
                                raise ValueError('Publication configuration changed')
                            if inputs(root, extraction)[0]!=pins:
                                raise ValueError('Archive changed before publication completed')
                            with transfer_client(config) as client:
                                state = advance(root, plan, client, enabled=True, get=session.get)
                            report.update(deployment_phase=state['phase'], remote_writes=True)
                            atomic_json(work/'report.json', report)
                            if state['phase']=='published':
                                report['status']='published'
                                atomic_json(control/'accepted.json', report)
                                break
                            if state['phase']=='blocked':
                                raise ValueError('Transfer failed; inspect saved deployment before retry')
                            time.sleep(15)
                        else:
                            raise TimeoutError('Publication pending; resume the same work directory')
            if activate:
                if report['status'] not in ('published', 'unchanged') or read(settings_path)!=settings:
                    raise ValueError('Verified publication and unchanged settings required')
                atomic_json(settings_path, {**settings, 'enabled': True})
                report['daily_publication_enabled']=True
        except BaseException as error:
            report.update(status='failed', error_type=type(error).__name__)
            raise
        finally:
            atomic_json(work/'report.json', report)
    return report
