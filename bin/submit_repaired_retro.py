"""Submit audited old-data cleanup followed by four independent 1979–2000 chains."""
import argparse
import json
import os
import subprocess
from pathlib import Path

from run_repaired_retro import CAMPAIGN, GATES


def submit_aligned(root, afterok=None):
    """Queue the new restart tests and bounded chains without deleting old evidence."""
    from hydro_ops.wrf_hydro.production import write_json

    campaign = 'aligned_fourfield_retro_v1'
    ledger = root/'nwm/status'/campaign/'submission.json'
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open('x') as handle:
        handle.write('{}\n')
    plan = {'campaign': campaign, 'status': 'submitting', 'jobs': [],
            'start': '1979-01-02', 'end': '1991-01-01',
            'spinup_campaign': 'aligned_fourfield_spinup_v1',
            'old_results_deleted': False}
    env = dict(os.environ)
    env.pop('SBATCH_RESERVATION', None)

    def submit(domain, ranks, stage, arguments, previous=None, year=None):
        command = ['sbatch', '--parsable', '--account=cnt108', '--qos=shared-128',
                   f'--ntasks={ranks}', '--kill-on-invalid-dep=yes',
                   f'--job-name=wrfh-{domain}-aligned-retro-{year or stage}']
        if previous:
            command.append(f'--dependency=afterok:{previous}')
        command += arguments
        row = {'domain': domain, 'ranks': ranks, 'stage': stage, 'year': year,
               'command': command, 'status': 'submission_pending'}
        plan['jobs'].append(row)
        write_json(ledger, plan)
        job = subprocess.check_output(command, cwd=root, env=env, text=True).strip().split(';')[0]
        if not job.isdigit():
            raise ValueError('Unrecognized scheduler response; inspect before retry')
        row.update(job_id=job, status='submitted')
        write_json(ledger, plan)
        return job

    try:
        for domain, ranks in [('cnrfc', 96), ('ucrb', 64), ('b120', 32), ('yampa', 32)]:
            gate_job = submit(domain, ranks, 'restart-test', [
                'slurm/test_repaired_retro_start.sh', domain,
                '--spinup-campaign', 'aligned_fourfield_spinup_v1'], previous=afterok)
            gate = root/'nwm/outputs'/domain/'tests'/f'repaired-retro-start-{gate_job}'/'acceptance.json'
            previous = gate_job
            for year in range(1979, 1991):
                previous = submit(domain, ranks, 'annual', [
                    'slurm/run_repaired_retro.sh', domain, str(year),
                    '--campaign', campaign, '--archive-gate', str(gate)], previous, year)
        plan['status'] = 'submitted'
    finally:
        write_json(ledger, plan)
    print(f'Submitted {len(plan["jobs"])} jobs; ledger: {ledger}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--submit', action='store_true')
    parser.add_argument('--aligned-fourfield', action='store_true',
                        help='New spin-up restart tests followed by isolated 1979–1990 chains')
    parser.add_argument('--afterok', type=int, help='Test gate preceding aligned startup checks')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    if args.aligned_fourfield:
        if args.submit:
            submit_aligned(root, args.afterok)
        else:
            print('4 restart tests + 48 annual jobs; 96/64/32/32 ranks; no deletion')
        return
    ledger = root/'nwm/status'/CAMPAIGN/'submission.json'
    if ledger.exists():
        raise ValueError('Submission ledger exists; inspect rather than duplicate chains')
    for domain, job in GATES.items():
        record = json.loads((root/'nwm/outputs'/domain/'tests'/
                             f'repaired-retro-start-{job}'/'acceptance.json').read_text())
        if record.get('status') != 'passed' or record.get('restart_equivalence') != 'passed':
            raise ValueError(f'Gate failed: {domain}')
    if not args.submit:
        print('Cleanup + 88 annual jobs, 1979–2000; 64/64/32/32 ranks. Year 2000 also waits for 5133400.')
        return
    env = dict(os.environ)
    env.pop('SBATCH_RESERVATION', None)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open('x') as f:
        f.write('[]\n')
    rows = []

    def submit(command, **details):
        job = subprocess.check_output(['sbatch', '--parsable', *command], cwd=root,
                                      env=env, text=True).strip().split(';')[0]
        rows.append(dict(job_id=job, command=command, **details))
        temporary = ledger.with_suffix('.tmp')
        temporary.write_text(json.dumps(rows, indent=2)+'\n')
        temporary.replace(ledger)
        print(json.dumps(rows[-1]), flush=True)
        return job

    cleanup = submit(['--job-name=wrfh-four-domains-delete-obsolete-results',
                      'slurm/cleanup_old_subdomain_results.sh'], stage='cleanup')
    for domain, ranks in [('cnrfc', 64), ('ucrb', 64), ('b120', 32), ('yampa', 32)]:
        previous = cleanup
        for year in range(1979, 2001):
            dependencies = previous + (':5133400' if year == 2000 else '')
            previous = submit([f'--dependency=afterok:{dependencies}', f'--ntasks={ranks}',
                               f'--job-name=wrfh-{domain}-corrected-rain-retro-{year}-monthly-rst',
                               'slurm/run_repaired_retro.sh', domain, str(year)],
                              domain=domain, year=year, ranks=ranks)


if __name__ == '__main__':
    main()
