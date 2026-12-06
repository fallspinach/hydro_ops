"""Isolated stable-PRISM commissioning using the maintained aligned kernels."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from hydro_ops.config import load_settings
from hydro_ops.forcing.aligned_nrt import snapshot
from hydro_ops.forcing.monthly_retro import release_receipts, stable_dependencies
from hydro_ops.forcing.nrt_aligned_cycle import accepted_candidate
from hydro_ops.forcing.nrt_cycle import RecentNrt, baseline_plan
from hydro_ops.forcing.repair_transaction import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--day', required=True, type=date.fromisoformat)
    parser.add_argument('--days', type=int, choices=range(1, 8), default=1)
    parser.add_argument('--stage', required=True, choices=('prepare', 'build', 'audit'))
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    work = args.workspace.resolve()
    work.relative_to(root/'forcing/work')
    work.mkdir(parents=True, exist_ok=True)
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}")
    scratch.mkdir(parents=True, exist_ok=True)
    report = {'status': 'running', 'day': str(args.day), 'days': args.days, 'stage': args.stage,
              'job_id': os.environ['SLURM_JOB_ID'], 'production_modified': False,
              'cron_enabled': False}
    def invoke(*command):
        subprocess.run([sys.executable, *map(str, command)], cwd=root, check=True)
    try:
        if args.stage == 'prepare':
            from hydro_ops.download.nldas2 import Nldas2Downloader
            from hydro_ops.download.prism import PrismDownloader
            settings = load_settings()
            PrismDownloader(settings).download_range(args.day-timedelta(days=2),
                args.day+timedelta(days=args.days+2), ('ppt', 'tmin', 'tmax'))
            _, targets = stable_dependencies(root, work/'baseline', args.day, args.days)
            source_pins = snapshot([*targets, *release_receipts(targets)])
            for source in [*targets, *release_receipts(targets)]:
                variable = source.name.split('_')[1]
                target = work/'prism'/variable/source.parent.parent.name/source.parent.name/source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            if snapshot(source_pins) != source_pins:
                raise ValueError('PRISM release changed during snapshot creation')
            as_of = datetime.now(UTC)
            engine = RecentNrt(root, scratch, as_of, baseline_root=work/'baseline',
                              output_root=work/'unused-hourly')
            inputs = []
            for offset in range(-3, args.days+3):
                day = args.day+timedelta(days=offset)
                try:
                    selections, record = baseline_plan(day, engine.layout, engine.config)
                except FileNotFoundError:
                    for delta in (-1, 0, 1):
                        Nldas2Downloader(settings).download_day(day+timedelta(days=delta),
                            aggregate_complete=True, allow_unpublished=False)
                    selections, record = baseline_plan(day, engine.layout, engine.config)
                if any(s.product != 'nldas2' for s in selections):
                    raise ValueError(f'Retro test requires complete NLDAS-2 context: {day}')
                inputs.extend(Path(row['path']) for row in record['files'])
            _, frozen = stable_dependencies(root, work/'baseline', args.day, args.days,
                                           prism_root=work/'prism')
            inputs.extend([*frozen, *release_receipts(frozen)])
            inputs.extend(Path(row['path']) for row in engine.assets)
            report.update(pins=snapshot(inputs), as_of=as_of.isoformat(),
                          stable_target_count=len(frozen), baseline_days=args.days+6,
                          cleanup_authorized=False, live_publication_authorized=False)
        else:
            pre = json.loads((work/'prepare.json').read_text())
            if pre['status'] != 'passed' or snapshot(pre['pins']) != pre['pins']:
                raise ValueError('Stable input snapshot is not current')
            if args.stage == 'build':
                engine = RecentNrt(root, scratch, datetime.fromisoformat(pre['as_of']),
                                  baseline_root=work/'baseline', output_root=work/'unused-hourly')
                for offset in range(-3, args.days+3):
                    engine.baseline_day(args.day+timedelta(days=offset))
                command = ['bin/build_aligned_nrt_candidate.py', '--stream', 'retro',
                           '--start', args.day, '--days', args.days, '--baseline-root', work/'baseline',
                           '--prism-root', work/'prism', '--receipt', work/'candidate.json']
                invoke(*command)
                candidate = json.loads((work/'candidate.json').read_text())
                before = snapshot([work/'candidate.json', *candidate['outputs']])
                invoke(*command)
                if snapshot(before) != before:
                    raise ValueError('Unchanged candidate repeat rewrote accepted work')
                report.update(candidate_report=candidate['candidate_report'],
                              repeat_unchanged=True, pins=before)
            else:
                built = json.loads((work/'build.json').read_text())
                if built['status'] != 'passed' or snapshot(built['pins']) != built['pins']:
                    raise ValueError('Candidate identity changed before audit')
                invoke('bin/audit_repair_readiness.py', '--candidate-report', built['candidate_report'],
                       '--output-directory', work/'audit', '--fullgrid', '--equivalence-gate',
                       root/'forcing/work/modern-temperature-equivalence-check-5368837.json')
                candidate = json.loads(Path(built['candidate_report']).read_text())
                audit = json.loads((work/'audit/report.json').read_text())
                if candidate.get('stream') != 'retro' or not accepted_candidate(candidate, audit):
                    raise ValueError('Stable candidate failed established acceptance gates')
                report.update(candidate_report=built['candidate_report'], repeat_unchanged=True,
                              next_gate='Isolated daily/monthly reductions, four-domain subsets and publication handoff')
            if snapshot(pre['pins']) != pre['pins']:
                raise ValueError('Input snapshot changed during commissioning')
        report['status'] = 'passed'
    except BaseException as error:
        report.update(status='failed', error=str(error))
        raise
    finally:
        atomic_json(work/f'{args.stage}.json', report)


if __name__ == '__main__':
    main()
