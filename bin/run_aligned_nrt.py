"""Bounded April–November continuation from accepted aligned retro checkpoints."""
# ruff: noqa: DTZ001
import argparse
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from netCDF4 import Dataset, num2date
from run_cnrfc_hu18_pilot import check_parameters, digest
from run_cnrfc_production import forcing_identity, run

from hydro_ops.forcing.combined_repair_release import POLICY
from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.wrf_hydro.production import restart_check, restart_names

CAMPAIGN = 'aligned_fourfield_nrt_v1'
GATES = {'cnrfc': '5601715', 'ucrb': '5601716', 'b120': '5601717', 'yampa': '5601718'}
START, END = datetime(2026, 4, 18), datetime(2026, 11, 1)


def read(path):
    return json.loads(Path(path).read_text())


def identity(path):
    return dict(zip(('inode', 'bytes', 'mtime_ns'), forcing_identity(path), strict=True))


def accepted_manifest(record, path, *, current=True, terminal_day=None):
    deferred = record.get('derived_products_deferred', [])
    allowed_deferred = bool(deferred) and all((x.get('resolution') == 'monthly' and x.get('period') == '2026-11')
        or (terminal_day is not None and x.get('resolution') == 'daily'
            and x.get('period') == terminal_day) for x in deferred)
    if not record.get('verified') or (current and record.get('derived_products_pending') and not allowed_deferred):
        raise ValueError(f'Unfinalized forcing: {path}')
    proof = record.get('combined_repair')
    if proof:
        if proof.get('status') != 'published' or proof.get('policy') != POLICY:
            raise ValueError(f'Unaccepted aligned forcing: {path}')
    else:
        proof = record.get('rain_repair', {})
        if (proof.get('status') != 'published' or not proof.get('boundary_window')
                or not proof.get('nonrain_compressed_chunks_unchanged')):
            raise ValueError(f'Unrecognized boundary correction: {path}')
        # A rain-only boundary patch must inherit an accepted four-field parent.
        parent = read(record['previous_manifest'])
        accepted_manifest(parent, path, current=False)
    if current and proof.get('published_identity') != identity(path):
        raise ValueError(f'Stale forcing receipt: {path}')
    audit = read(proof['candidate_audit'])
    if audit.get('status') != 'passed':
        raise ValueError(f'Unaccepted candidate evidence: {path}')


def preflight(root, state, first=START, end=END):
    pins = {}
    day = first
    while day <= end:
        relative = day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
        parent = root/'forcing/outputs/conus/nrt/hourly'/relative
        accepted_manifest(read(str(parent)+'.manifest.json'), parent,
                          terminal_day=str(end.date()) if end == datetime(2026, 11, 18) else None)
        pins[str(parent)] = forcing_identity(parent)
        for domain in GATES:
            target = root/'forcing/outputs'/domain/'nrt/hourly'/relative
            receipt = read(str(target)+'.subset.json')
            source = Path(receipt['source'])
            if source not in (parent, root/'forcing/outputs/cnrfc/nrt/hourly'/relative,
                              root/'forcing/outputs/ucrb/nrt/hourly'/relative):
                raise ValueError('Unexpected subset parent')
            if (receipt.get('status') != 'passed' or receipt.get('records') != 24
                    or receipt.get('missing_active_values') != 0
                    or receipt.get('retained_values_exact_match') is not True
                    or receipt['source_identity'] != forcing_identity(source)
                    or receipt['output_identity'] != forcing_identity(target)):
                raise ValueError(f'Stale subset: {target}')
            with Dataset(target) as ds:
                t = ds['time']; stamps = num2date(t[:], t.units, only_use_cftime_datetimes=False)
                if list(stamps) != [day+timedelta(hours=i) for i in range(24)]:
                    raise ValueError(f'Incomplete calendar forcing: {target}')
            pins[str(target)] = forcing_identity(target)
        day += timedelta(days=1)
    for domain, job in GATES.items():
        test = root/f'nwm/outputs/{domain}/tests/repaired-retro-start-{job}/acceptance.json'
        gate = read(test)
        if (gate.get('status') != 'passed' or gate.get('restart_equivalence') != 'passed'
                or not gate.get('nrt_handoff') or gate.get('domain') != domain
                or not all(gate[k].get('all_archived_records_verified') for k in ('continuous', 'resumed'))):
            raise ValueError('Warm handoff test not accepted')
        initial = root/f'nwm/restarts/{domain}/retro/aligned_fourfield_retro_v1/2026/04'
        pair = [initial/n for n in restart_names(START)]
        restart_check(pair, START)
        if [digest(p) for p in pair] != gate['initial_checkpoint_sha256']:
            raise ValueError('Tested initialization changed')
        check_parameters(root/'nwm/static/domains'/domain)
        atomic_json(state/f'{domain}.json', {'status': 'passed', 'domain': domain,
            'campaign': CAMPAIGN, 'forcing_lineage_verified': True,
            'restart_equivalence': 'passed', 'all_archived_records_verified': True,
            'midnight_merge_tested': True, 'archive_policy': 'explicit_record_stack_v1',
            'handoff_test': str(test), 'handoff_sha256': digest(test),
            'initial_restart_sha256': {str(p): digest(p) for p in pair}})
    atomic_json(state/'forcing.json', {'status': 'passed', 'start': str(first), 'end': str(end), 'pins': pins})
    atomic_json(state/'acceptance.json', {'status': 'passed', 'forcing_days': (end-first).days+1,
        'domains': list(GATES), 'end': str(end), 'model_days': (end-first).days})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--preflight', action='store_true')
    p.add_argument('--november', action='store_true', help='Separately gated November 1–18 continuation')
    p.add_argument('--domain', choices=tuple(GATES))
    p.add_argument('--month', type=int, choices=range(4, 12))
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    state = root/'nwm/status'/CAMPAIGN
    if args.november:
        state = state/'november'
    if args.preflight:
        preflight(root, state, datetime(2026, 11, 1), datetime(2026, 11, 18)) if args.november else preflight(root, state)
        return
    if args.domain is None or args.month is None:
        p.error('Require domain and month')
    if (args.month == 11) != args.november:
        p.error('November requires its separate --november gate')
    assert read(state/'acceptance.json')['status'] == 'passed'
    begin = max(START, datetime(2026, args.month, 1))
    end = datetime(2026, 11, 18) if args.november else datetime(2026, args.month+1, 1)
    gate = state/f'{args.domain}.json';record = read(gate)
    assert digest(Path(record['handoff_test'])) == record['handoff_sha256']
    for path, sha in record['initial_restart_sha256'].items():
        assert digest(Path(path)) == sha
    pins = read(state/'forcing.json')['pins']
    day = begin
    while day <= end:
        for domain in ('conus', args.domain):
            path = root/'forcing/outputs'/domain/'nrt/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
            if forcing_identity(path) != pins[str(path)]:
                raise ValueError(f'Forcing changed after preflight: {path}')
        day += timedelta(days=1)
    if args.month == 4:
        initial = root/f'nwm/restarts/{args.domain}/retro/aligned_fourfield_retro_v1/2026/04'
    else:
        previous_start = START if args.month == 5 else datetime(2026, args.month-1, 1)
        previous = read(root/f'nwm/runs/{args.domain}/nrt/{CAMPAIGN}'/f'{previous_start:%Y%m%d}-{begin:%Y%m%d}-passed.json')
        if not previous.get('passed') or previous['end'] != str(begin):
            raise ValueError('Previous month not accepted')
        initial = root/f'nwm/restarts/{args.domain}/nrt/{CAMPAIGN}'/begin.strftime('%Y/%m')
    run(root, 2026, campaign=CAMPAIGN, archive_gate=gate, stream='nrt',
        start_date=str(begin.date()), end_date=str(end.date()), initial_restart_dir=initial,
        forcing_root=root/f'forcing/outputs/{args.domain}/nrt/hourly', domain=args.domain)


if __name__ == '__main__':
    main()
