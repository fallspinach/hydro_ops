"""Bounded scratch/workspace I/O benchmarks; never publish production files."""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

from netCDF4 import Dataset

from hydro_ops.forcing.combined_repair_release import (
    PREPARED_STATE,
    stage_live_candidate,
    verify_payloads,
)
from hydro_ops.forcing.rain_repair_writer import digest, fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepared', type=Path)
    mode.add_argument('--compare-timing', nargs=2, type=int)
    mode.add_argument('--compare-candidates', nargs=2, type=int)
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    output = root/'forcing/work'/f'repair-io-{job}.json'
    report = {'status': 'running', 'production_modified': False}
    try:
        if args.compare_timing:
            runs = [json.loads((root/'forcing/work'/f'modern-combined-{j}.json').read_text())
                    for j in args.compare_timing]
            assert all(r['status'] == 'completed_timing_benchmark' for r in runs)
            assert runs[0]['start'] == runs[1]['start']
            assert runs[0]['payloads'] and runs[0]['payloads'] == runs[1]['payloads']
            report.update(hours=len(runs[0]['payloads']), jobs=args.compare_timing,
                          seconds=[r['replay_seconds'] for r in runs],
                          speedup=runs[0]['replay_seconds']/runs[1]['replay_seconds'])
        elif args.compare_candidates:
            runs = [json.loads((root/'forcing/work'/f'combined-repair-{j}/report.json').read_text())
                    for j in args.compare_candidates]
            assert all(r['status'] == 'completed_diagnostic' for r in runs)
            assert runs[0]['start'] == runs[1]['start'] and runs[0]['days'] == runs[1]['days']
            for left, right in zip(runs[0]['files'], runs[1]['files'], strict=True):
                verify_payloads(left['candidate'], right['candidate'])
            report.update(jobs=args.compare_candidates, days=runs[0]['days'],
                          seconds=[r['elapsed_seconds'] for r in runs],
                          phases=[r['phases'] for r in runs])
        else:
            source = args.prepared.resolve()
            before = fingerprint(source)
            directory = root/'forcing/work'/f'repair-io-{job}'
            directory.mkdir(exist_ok=False)
            scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}")/'stage.nc'
            legacy = directory/'legacy.nc'
            tick = time.monotonic()
            mode = stage_live_candidate(source, legacy, scratch)
            assert mode == 'legacy_metadata_copy', 'Select an old prepared file'
            report['legacy_seconds'] = time.monotonic()-tick
            # Production preparation now writes final metadata before its payload
            # audit. Simulate that layout privately; do not modify the old source.
            prepared = directory/'prepared.nc'
            shutil.copy2(source, prepared)
            with Dataset(prepared, 'r+') as ds:
                ds.prism_reconciliation_accepted = 'true'
                ds.publication_state = PREPARED_STATE
            verify_payloads(source, prepared)
            candidate = directory/'linked.nc'
            tick = time.monotonic()
            assert stage_live_candidate(prepared, candidate, scratch) == 'immutable_prepared_hardlink'
            report['link_seconds'] = time.monotonic()-tick
            tick = time.monotonic()
            assert digest(candidate) == digest(prepared)
            report['hash_comparison_seconds'] = time.monotonic()-tick
            verify_payloads(legacy, candidate)
            assert fingerprint(source) == before
            report['bytes'] = source.stat().st_size
        report['status'] = 'passed_exact_payload_check'
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        raise
    finally:
        output.write_text(json.dumps(report, indent=2)+'\n')
        print(output, flush=True)


if __name__ == '__main__':
    main()
