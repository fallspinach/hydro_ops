"""Durable after-any trial report; never publish or blindly retry failures."""
import argparse
import json
import os
import subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--array-job', required=True, type=int)
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    reports = []
    for task, day in enumerate(('20030115', '20030715')):
        log = root/'forcing/logs'/f'thermal-fullgrid-{args.array_job}_{task}.out'
        # SLURM arrays have distinct concrete JobIds, not necessarily array+index.
        query = subprocess.run(['sacct', '-X', '-j', f'{args.array_job}_{task}',
                                '-o', 'JobIDRaw,State', '-n', '-P'],
                               text=True, capture_output=True, check=True)
        rows = [line.split('|') for line in query.stdout.splitlines() if line.strip()]
        if len(rows) != 1:
            raise RuntimeError(f'Cannot resolve task identity: {query.stdout}')
        job, state = rows[0][:2]
        path = root/'forcing/work'/f'thermal-fullgrid-{day}-{job}'/'report.json'
        record = {'task': task, 'job': job, 'state': state, 'log': str(log), 'report': str(path)}
        if path.exists():
            r = json.loads(path.read_text())
            tiles = r.get('tiles', [])
            record.update(status=r['status'], error=r.get('error'), tiles=len(tiles),
                          elapsed_seconds=r['elapsed_seconds'],
                          corrected_cells=sum(t['corrected_cells'] for t in tiles),
                          candidate=r.get('candidate'))
        else:
            record['status'] = 'missing_report'
        record['passed'] = (state == 'COMPLETED' and record['status'] == 'completed_diagnostic'
                            and record['tiles'] == 240 and record['corrected_cells'] > 0
                            and Path(record['candidate']).is_file())
        reports.append(record)
    passed = all(r['passed'] for r in reports)
    result = {'array_job': args.array_job, 'status': 'diagnostics_complete' if passed else 'needs_attention',
              'scientific_acceptance': False, 'production_modified': False, 'tasks': reports,
              'next_action': 'Review scientific metrics' if passed else 'Inspect failed task; do not blindly retry'}
    path = root/'forcing/work'/f'thermal-trial-completion-{args.array_job}.json'
    path.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2), flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
