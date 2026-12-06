"""After-any job-specific summary; never certifies or publishes production forcing."""
import json
import os
import subprocess
import sys
from pathlib import Path


def reports_live_changes(item):
    days = item.get('days', [])
    if not isinstance(days, list):
        days = []
    return item.get('production_modified') is True or any(
        d.get('publication', {}).get('status') in ('published', 'already_published')
        and '/forcing/outputs/' in d.get('publication', {}).get('path', '')
        for d in days if isinstance(d, dict))


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    report = {'production_modified': None, 'scientific_acceptance': False, 'jobs': {}}
    for argument in sys.argv[1:]:
        name, job = argument.split('=', 1)
        assert job.isdigit()
        result = subprocess.run(['sacct', '-X', '-j', job, '-n', '-P',
                                 '--format=JobID,JobIDRaw,State,Elapsed,ExitCode'],
                                check=True, capture_output=True, text=True)
        rows = [line.split('|') for line in result.stdout.splitlines() if line.strip()]
        records = []
        for row in rows:
            raw = row[1]
            patterns = [f'repair-io-{raw}.json', f'combined-release-{raw}.json', f'combined-repair-{raw}/report.json', f'modern-combined-{raw}.json',
                        f'repair-readiness-{raw}/report.json', f'repair-boundary-check-{raw}.json',
                        f'nrt-repair-source-audit-{raw}.json', f'parallel-rain-check-{raw}.json',
                        f'repair-nrt-handoff-{raw}/report.json',
                        f'hrrr-repaired-equivalence-{raw}.json',
                        f'fullsize-repair-publication-{raw}/report.json',
                        f'repair-complete-month-{raw}/report.json',
                        f'temperature-tie-diagnostics-{raw}.json']
            paths = [root/'forcing/work'/pattern for pattern in patterns]
            paths += [root/f'nwm/outputs/{domain}/retro/tests/repair-readiness-{raw}/report.json' for domain in ('cnrfc', 'ucrb')]
            artifacts = []
            for path in paths:
                if path.is_file():
                    item = json.loads(path.read_text())
                    if reports_live_changes(item):
                        report['production_modified'] = True
                    artifacts.append({'path': str(path), 'status': item.get('status'),
                                      'error': item.get('error'), 'elapsed_seconds': item.get('elapsed_seconds', item.get('total_seconds'))})
            records.append({'job': row[0], 'actual_job': raw, 'state': row[2], 'elapsed': row[3],
                            'exit': row[4], 'artifacts': artifacts})
        report['jobs'][name] = records
    okay = all(rows and all(r['state'] == 'COMPLETED' and r['exit'] == '0:0' for r in rows)
               for rows in report['jobs'].values())
    report['status'] = 'jobs_completed_scientific_review_required' if okay else 'needs_attention'
    output = root/'forcing/work'/f'repair-readiness-campaign-{os.environ["SLURM_JOB_ID"]}.json'
    output.write_text(json.dumps(report, indent=2)+'\n')
    print(output, flush=True)


if __name__ == '__main__':
    main()
