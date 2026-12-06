"""After-any collector and isolated thermal assembly; no live publication/retries."""
import argparse
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

import h5py

from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.temperature_refresh import CHANGED, unchanged_payloads

LOG = logging.getLogger(__name__)


def task_job(array, task):
    result = subprocess.run(['sacct', '-X', '-j', f'{array}_{task}', '-o', 'JobIDRaw,State', '-n', '-P'],
                            check=True, capture_output=True, text=True)
    rows = [r.split('|') for r in result.stdout.splitlines() if r.strip()]
    if len(rows) != 1 or rows[0][1] != 'COMPLETED':
        raise RuntimeError(f'Task {array}_{task} not completed: {result.stdout}')
    return rows[0][0]


def assemble(sources, destination):
    """Transfer each owner's complete compressed chunks, checking exact readback."""
    ranges = [(r['row_start'], r['row_stop']) for r in sources]
    if ranges != [(0, 1024), (1024, 2048), (2048, 3072), (3072, 3840)]:
        raise ValueError(f'Unexpected stripe ownership: {ranges}')
    pins = {r['candidate']: fingerprint(Path(r['candidate'])) for r in sources}
    shutil.copy2(sources[0]['candidate'], destination)
    chunks = 0
    with h5py.File(destination, 'r+') as out:
        for r in sources:
            with h5py.File(r['candidate']) as src:
                for name in CHANGED:
                    a, b = src[name], out[name]
                    if a.shape != b.shape or a.dtype != b.dtype or a.chunks != b.chunks:
                        raise ValueError('Stripe encoding mismatch')
                    if a.chunks != (1, 256, 256):
                        raise ValueError(f'Unexpected chunk layout: {a.chunks}')
                    for h in range(a.shape[0]):
                        for y in range(r['row_start'], r['row_stop'], a.chunks[1]):
                            for x in range(0, a.shape[2], a.chunks[2]):
                                offset = (h, y, x)
                                mask, payload = a.id.read_direct_chunk(offset)
                                b.id.write_direct_chunk(offset, payload, filter_mask=mask)
                                if b.id.read_direct_chunk(offset) != (mask, payload):
                                    raise ValueError('Compressed chunk readback mismatch')
                                chunks += 1
    if any(fingerprint(Path(p)) != pin for p, pin in pins.items()):
        raise ValueError('Stripe changed during assembly')
    return chunks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kind', choices=['thermal', 'rain'], required=True)
    p.add_argument('--array-job', type=int, required=True)
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    output = root/'forcing/work'/f'{args.kind}-parallel-trial-{args.array_job}'
    output.mkdir(exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False, 'results': []}
    started = time.monotonic()
    failed = False
    groups = [('20030115', range(4)), ('20030715', range(4, 8))] if args.kind == 'thermal' else [(str(i), [i]) for i in range(4)]
    for label, tasks in groups:
        record = {'label': label}
        try:
            jobs = [task_job(args.array_job, i) for i in tasks]
            if args.kind == 'thermal':
                sources = [json.loads((root/'forcing/work'/f'thermal-fullgrid-{label}-{j}'/'report.json').read_text()) for j in jobs]
                for r in sources:
                    if r['status'] != 'completed_diagnostic' or len(r['tiles']) != (r['row_stop']-r['row_start'])//256:
                        raise ValueError('Stripe incomplete')
                candidate = output/f'{label}.LDASIN_DOMAIN1'
                tick = time.monotonic()
                record['changed_chunks_verified'] = assemble(sources, candidate)
                original = root/'forcing/outputs/conus/retro/hourly'/label[:4]/label[4:6]/candidate.name
                record['unchanged_chunks_verified'] = unchanged_payloads(original, candidate)
                record['assembly_audit_seconds'] = time.monotonic()-tick
                record['candidate'] = str(candidate)
                record['stripe_reports'] = sources
            else:
                r = json.loads((root/'forcing/work'/f'prism-retiming-calendar-{jobs[0]}'/'report.json').read_text())
                if r['status'] != 'completed_benchmark_only':
                    raise ValueError('Rain benchmark incomplete')
                record['benchmark'] = r
                record['strong_support_exceptions'] = sum(w['spatial_reuse_diagnostic']['hard_outside_strict_tolerance'] for w in r['windows'])
                record['reuse_eligible_for_further_review'] = all(
                    w['spatial_reuse_diagnostic'].get('spatial_reuse_verified', False) for w in r['windows'])
            record['status'] = 'diagnostic_complete'
        except Exception as exc:
            LOG.exception('Trial group %s failed', label)
            record.update(status='needs_attention', error=repr(exc))
            failed = True
        report['results'].append(record)
    report.update(status='needs_attention' if failed else 'diagnostics_complete', elapsed_seconds=time.monotonic()-started)
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k != 'results'}), flush=True)
    print(output/'report.json', flush=True)
    if failed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
