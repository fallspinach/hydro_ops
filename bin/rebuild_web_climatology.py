"""Rebuild a complete raster collection after a validated climatology cutover.

Reuse maintained rendering, masking and ordered Globus publication. No old
climatology or model data are deleted. Cron/model schedules remain unchanged.
"""
import argparse
import os
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import build_web_daily_collection as collection
import requests

from hydro_ops.web.globus_transfer import atomic_json, digest, lock, transfer_client
from hydro_ops.web.history import select
from hydro_ops.web.live_cycle import configuration_guard
from hydro_ops.web.publication import advance, prepare, raster_inventory

ROOT = Path(__file__).resolve().parents[1]


def rendering_plan(out, spec, cpu_limit):
    """Use the maintained bounded scheduler for independent shared-node renders."""
    if cpu_limit not in (64, 128, 256):
        raise ValueError('Unsupported render CPU budget')
    representatives = set()
    for domain in collection.renderer.TABLES:
        for product, resolution in [('nwm', 'daily'), ('forcing', 'monthly')]:
            matches = [i for i, task in enumerate(spec['tasks']) if task['domain'] == domain and any(
                item['product'] == product and item['resolution'] == resolution for item in task['items'])]
            if matches:
                representatives.add(matches[0])
    tasks = []
    for i in range(len(spec['tasks'])):
        tasks.append({'key': f'web-render-{i:03}', 'stage': 'render', 'cpus': 8,
                      'scratch_gb': 16, 'minutes': 60,
                      'command': ['@python@', 'bin/build_web_daily_collection.py', 'worker',
                                  '--output', str(out), '--task', str(i)],
                      'required': [] if i in representatives else [f'web-render-{j:03}' for j in sorted(representatives)],
                      'retry_safe': True,
                      'acceptance': [{'path': str(out/'results'/f'{i}.json'), 'equals': {'status': 'passed'}}]})
    names = set(spec['processing']['codeSha256']) | {
        'bin/run_forcing_campaign.py', 'src/hydro_ops/forcing/campaign_controller.py',
        'src/hydro_ops/forcing/repair_schedule.py', 'bin/build_web_daily_collection.py',
        'bin/rebuild_web_climatology.py'}
    return {'scope': 'Frozen web collection rendering only; representative maps first, no live writes in child jobs',
            'cpu_limit': cpu_limit, 'stage_limits': {'render': cpu_limit//8},
            'max_retries': 2, 'max_controller_seconds': 21600,
            'pinned_files': {name: digest(ROOT/name) for name in sorted(names)}, 'tasks': tasks}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--start', type=date.fromisoformat, required=True)
    p.add_argument('--end', type=date.fromisoformat, required=True)
    p.add_argument('--render-cpus', type=int, default=256)
    p.add_argument('--publish', action='store_true')
    p.add_argument('--incremental', action='store_true', help='Reuse unchanged accepted images with unchanged renderer and climatology')
    p.add_argument('--upstream-receipt', type=Path, action='append', default=[])
    args = p.parse_args()
    if not os.environ.get('SLURM_JOB_ID') or args.render_cpus not in (64, 128, 256):
        p.error('SLURM and a 64, 128 or 256 render-CPU budget required')
    base, out = args.base.resolve(), args.output.resolve()
    out.relative_to(ROOT/'web/work')
    state_path = out/'cutover.json'
    state = {'status': 'running', 'base': str(base.relative_to(ROOT)),
             'climatology_tables': collection.renderer.TABLES,
             'model_campaign': collection.renderer.MODEL_CAMPAIGN,
             'old_tables_deleted': False, 'remote_publication': args.publish}
    control = ROOT/'web/status/daily'
    control.mkdir(parents=True, exist_ok=True)
    with lock(control/'operational-cycle.lock'), lock(control/'coordinator.lock'):
        try:
            if not (out/'cycle.json').exists():
                collection.prepare(base, out, args.start, args.end, set(), args.upstream_receipt, full_rebuild=not args.incremental)
            cycle = collection.checked(out)
            if not args.incremental and (not cycle.get('fullRebuild') or cycle['reused']):
                raise ValueError('Cutover requires a full rebuild, not old-image reuse')
            spec = collection.read(out/'render/plan.json')
            if spec.get('climatologyTables') != {k:list(v) for k,v in collection.renderer.TABLES.items()}:
                raise ValueError('Climatology selection changed')
            state.update(stage='representative_maps', tasks=len(spec['tasks']))
            atomic_json(state_path, state)

            plan = rendering_plan(out, spec, args.render_cpus)
            plan_path = out/'render-campaign.json'
            if plan_path.exists():
                if collection.read(plan_path) != plan:
                    raise ValueError('Render campaign changed; retain existing jobs for review')
            else:
                atomic_json(plan_path, plan)
            state.update(stage='distributed_rendering', render_cpu_cap=args.render_cpus,
                         max_render_jobs=args.render_cpus//8,
                         rendering_state=str((out/'render-campaign-state.json').relative_to(ROOT)))
            atomic_json(state_path, state)
            subprocess.run([sys.executable, str(ROOT/'bin/run_forcing_campaign.py'),
                            '--plan', str(plan_path), '--state', str(out/'render-campaign-state.json')], check=True)
            collection.finalize(out)
            publication = out/'publication'
            # Never reduce published history or downgrade Retro to NRT.
            for domain in collection.renderer.TABLES:
                old = collection.read(base/domain/'availability.json')['assets']
                new = collection.read(publication/domain/'availability.json')['assets']
                _, comparison = select(old, new)
                old_keys = {(r['product'],r['variable'],r['resolution'],r['date']) for r in old}
                new_keys = {(r['product'],r['variable'],r['resolution'],r['date']) for r in new}
                if not old_keys <= new_keys:
                    raise ValueError('Full cutover would drop published dates')
                state.setdefault('comparison', {})[domain] = comparison
            # A subsequent daily cycle must accept the new static pins and reuse PNGs.
            no_op = out/'incremental-check'
            if not (no_op/'cycle.json').exists():
                collection.prepare(publication, no_op, args.start, args.start, set(), [])
            repeat = collection.checked(no_op)
            if repeat['tasks'] or not repeat['reused']:
                raise ValueError('New collection is not reusable by routine daily cycles')
            state.update(stage='local_accepted', incremental_noop_passed=True)
            atomic_json(state_path, state)
            if args.publish:
                deployment_record = out/'deployment.json'
                config = collection.read(ROOT/'config/web_globus.json')
                configuration_guard(ROOT, config)
                if deployment_record.exists():
                    deployment = ROOT/collection.read(deployment_record)['plan']
                else:
                    deployment = prepare(ROOT, publication, raster_inventory(publication), config)
                    atomic_json(deployment_record, {'plan': str(deployment.relative_to(ROOT))})
                deadline = time.monotonic()+7200
                with requests.Session() as session:
                    while time.monotonic()<deadline:
                        configuration_guard(ROOT, config)
                        collection.checked(out)
                        for name, pin in spec['pins'].items():
                            if collection.renderer.identity(ROOT/name) != pin:
                                raise ValueError('Scientific source changed before deployment completed')
                        with transfer_client(config) as client:
                            deployment_state = advance(ROOT, deployment, client, enabled=True, get=session.get)
                        state.update(stage='deployment', deployment=str(deployment.relative_to(ROOT)),
                                     deployment_phase=deployment_state['phase'])
                        atomic_json(state_path, state)
                        if deployment_state['phase']=='published':
                            break
                        if deployment_state['phase']=='blocked':
                            raise ValueError('Transfer failed; retain deployment for explicit retry')
                        time.sleep(20 if deployment_state['phase']=='waiting' else 1)
                    else:
                        raise TimeoutError('Deployment pending; resume saved plan')
            state.update(status='passed', stage='published' if args.publish else 'local_accepted',
                         publication=str(publication.relative_to(ROOT)),
                         acceptance_sha256=digest(publication/'acceptance.json'))
        except BaseException as exc:
            # Do not leak authentication exception bodies into logs or reports.
            state.update(status='needs_attention', error_type=type(exc).__name__)
            raise
        finally:
            atomic_json(state_path, state)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # noqa: BLE001 -- SDK credential protection
        raise SystemExit(f'{type(exc).__name__}: climatology cutover stopped; inspect stage reports.') from None
