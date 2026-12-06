"""Yearly corrected-forcing reruns, initialized only from the new domain spinups."""
# ruff: noqa: DTZ001
import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from run_cnrfc_hu18_pilot import check_parameters, digest
from run_cnrfc_production import run

from hydro_ops.wrf_hydro.production import restart_names

CAMPAIGN = 'repaired_rain_retro_v1'
GATES = {'cnrfc': '5150178', 'ucrb': '5150179', 'b120': '5150180', 'yampa': '5150181'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('domain', choices=tuple(GATES))
    parser.add_argument('year', type=int, choices=range(1979, 2027))
    parser.add_argument('--campaign', choices=(CAMPAIGN, 'aligned_fourfield_retro_v1'), default=CAMPAIGN)
    parser.add_argument('--archive-gate', type=Path)
    parser.add_argument('--end-date', choices=('2026-04-18',), help='Explicit terminal date for the partial 2026 retro run')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    aligned = args.campaign == 'aligned_fourfield_retro_v1'
    if args.end_date and (not aligned or args.year != 2026):
        parser.error('Partial endpoint is restricted to aligned 2026 retro')
    if aligned and args.year == 2026 and args.end_date is None:
        parser.error('Aligned 2026 requires the explicit April 18 endpoint')
    if not aligned:
        if args.year > 2000:
            raise ValueError('Legacy campaign remains bounded through 2000')
        cleanup = json.loads((root/'nwm/status'/CAMPAIGN/'cleanup.json').read_text())
        if cleanup.get('status') != 'passed':
            raise ValueError('Old-result cleanup not accepted')
    check_parameters(root/'nwm/static/domains'/args.domain)
    gate = root/'nwm/outputs'/args.domain/'tests'/f'repaired-retro-start-{GATES[args.domain]}'/'acceptance.json'
    if aligned:
        if args.archive_gate is None:
            raise ValueError('Aligned campaign requires its startup gate')
        gate = args.archive_gate
    record = json.loads(gate.read_text())
    if record.get('status') != 'passed' or record.get('restart_equivalence') != 'passed':
        raise ValueError('Startup tests not accepted')
    if record.get('domain') != args.domain or (aligned and record.get('spinup_campaign') != 'aligned_fourfield_spinup_v1'):
        raise ValueError('Startup gate domain/spinup mismatch')
    if args.year == 1979:
        initial = gate.parent/'initialization'
        if {n: digest(initial/n) for n in restart_names(datetime(1979, 1, 2))} != record['initial_restart_sha256']:
            raise ValueError('Tested initialization changed')
    else:
        previous = json.loads((root/'nwm/runs'/args.domain/'retro'/args.campaign/f'{args.year-1}-passed.json').read_text())
        if not previous.get('passed') or previous.get('end') != str(datetime(args.year, 1, 1)):
            raise ValueError('Previous year not accepted')
        initial = root/'nwm/restarts'/args.domain/'retro'/str(args.year)/'01'
        if aligned:
            initial = root/'nwm/restarts'/args.domain/'retro'/args.campaign/str(args.year)/'01'
    run(root, args.year, campaign=args.campaign, archive_gate=gate,
        initial_restart_dir=initial, domain=args.domain, end_date=args.end_date)


if __name__ == '__main__':
    main()
