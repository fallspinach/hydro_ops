"""Collect the four-date production baseline equivalence test, without publication."""
import json
import os
import sys
from pathlib import Path

from finish_parallel_repair_trials import task_job


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])/'forcing/work'
    report = {'status': 'running', 'production_modified': False, 'dates': []}
    try:
        for i in range(4):
            job = task_job(int(sys.argv[1]), i)
            path = root/f'modern-temperature-equivalence-{job}.json'
            r = json.loads(path.read_text())
            report['dates'].append({'report': str(path), 'day': r['day'], 'status': r['status'],
                                    'max_abs_K': max((h['max_abs_K'] for h in r['hours']), default=None)})
            assert r['status'] == 'passed_baseline_temperature_equivalence' and len(r['hours']) == 24
        report['status'] = 'passed_96_hour_baseline_gate'
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        path = root/f'modern-temperature-equivalence-check-{os.environ["SLURM_JOB_ID"]}.json'
        path.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
