"""Run or resume a bounded forcing campaign from an immutable reviewed JSON plan."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

from hydro_ops.forcing.campaign_controller import advance, load_state, slurm_states, validate
from hydro_ops.forcing.repair_transaction import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--once', action='store_true', help='One tick; subsequent invocations resume')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    os.chdir(root)
    if not os.environ.get('SLURM_JOB_ID'):
        parser.error('Run the controller in a small SLURM allocation')
    plan = json.loads(args.plan.read_text())
    validate(plan)
    args.state.parent.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith('SBATCH_')}
    env['OMP_NUM_THREADS'] = env['OPENBLAS_NUM_THREADS'] = '1'
    with args.state.with_suffix('.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = load_state(plan, args.state)
        start = time.monotonic()
        previous = state.get('controller_seconds', 0)

        def submit(spec, arguments):
            command = [a.replace('@python@', sys.executable) for a in arguments]
            body = 'set -euo pipefail; source bin/project_environment.sh; exec '+shlex.join(command)
            minutes = spec['minutes']
            argv = ['sbatch', '--parsable', '--partition=shared-128', '--qos=shared-128',
                    '--account=cnt108', '--nodes=1', '--ntasks=1',
                    f"--cpus-per-task={spec['cpus']}", '--mem-per-cpu=2000M',
                    f"--tmp={spec['scratch_gb']}G", f'--time={minutes//60:02}:{minutes%60:02}:00',
                    f"--job-name=forcing-campaign-{spec['key']}",
                    '--output=forcing/logs/forcing-campaign-%j.out',
                    '--wrap', 'bash -c '+shlex.quote(body)]
            return subprocess.check_output(argv, env=env, text=True, timeout=60).strip().split(';')[0]

        while True:
            state['controller_seconds'] = previous+time.monotonic()-start
            if state['controller_seconds'] >= min(plan.get('max_controller_seconds', 158400), 158400):
                state.update(status='budget_exhausted', blocker='Controller time budget reached; children preserved')
                atomic_json(args.state, state)
                return 1
            try:
                for name, digest in plan.get('pinned_files', {}).items():
                    if hashlib.sha256((root/name).read_bytes()).hexdigest() != digest:
                        raise ValueError(f'Campaign code/configuration changed: {name}')
                ids = [str(r['attempts'][-1]['job']) for r in state['tasks'].values()
                       if r['status'] == 'active']
                observed = slurm_states(ids, env)
                state.pop('accounting_unavailable_since', None)
                state.pop('accounting_error', None)
                if state.get('blocker') == 'SLURM unavailable; no new submissions':
                    state.pop('blocker')
                advance(plan, state, root, args.state, observed, submit)
            except (subprocess.SubprocessError, OSError) as error:
                since = state.setdefault('accounting_unavailable_since', time.time())
                state['accounting_error'] = str(error)
                if time.time()-since >= 900:
                    state.update(status='needs_attention', blocker='SLURM unavailable; no new submissions')
                atomic_json(args.state, state)
            except ValueError as error:
                state.update(status='needs_attention', blocker=str(error))
                atomic_json(args.state, state)
            if state['status'] in ('completed', 'needs_attention'):
                print(json.dumps({'status': state['status'], 'counts': state.get('counts'),
                                  'blocker': state.get('blocker'), 'state': str(args.state)}), flush=True)
                return int(state['status'] != 'completed')
            if args.once:
                return 0
            time.sleep(60)


if __name__ == '__main__':
    raise SystemExit(main())
