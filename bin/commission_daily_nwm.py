"""Prepare and review acceptance-gated daily model recommissioning."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from netCDF4 import Dataset, num2date

from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.wrf_hydro.channel_archive import identity
from hydro_ops.wrf_hydro.production import restart_check, restart_names


def read(path):
    return json.loads(Path(path).read_text())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--stage',choices=('prepare','review'),required=True)
    args=parser.parse_args()
    root=Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    work=args.workspace.resolve()
    work.relative_to(root/'nwm/status')
    plan=read(work/'plan.json')
    report={'status':'running','stage':args.stage,'job_id':os.environ['SLURM_JOB_ID'],
            'routine_model_activation':False,'domains':{}}
    try:
        if args.stage=='prepare':
            promotion=root/'nwm/status/aligned_fourfield_nrt_v1/promotion.json'
            if read(promotion)['status']!='promoted':raise ValueError('Aligned archive is not promoted')
            configs={}
            for domain,row in plan['domains'].items():
                config_path=root/f'config/{domain}_nrt_daily.json'
                old=read(config_path)
                atomic_json(work/f'{domain}-config-before.json',old)
                start,end=map(datetime.fromisoformat,(plan['start'],plan['end']))
                history=root/f'nwm/runs/{domain}/nrt/aligned_fourfield_nrt_v1/20261101-20261118/accepted.json'
                accepted=read(history)
                if accepted.get('status')!='passed' or accepted.get('rst_typ')!=1 or accepted['end']!=str(start):
                    raise ValueError('Latest aligned history not accepted')
                # Do not assume that the new archive matches the model's inputs.
                checked=0
                for record in history.parent.parent.glob('*/accepted.json'):
                    data=read(record)
                    if not data.get('passed'):raise ValueError('Incomplete aligned history')
                    for path,pin in data['forcing_identities'].items():
                        if identity(Path(path))!=pin:raise ValueError(f'Earlier forcing revised: {path}')
                        checked+=1
                folder=root/f'nwm/restarts/{domain}/nrt'/start.strftime('%Y/%m')
                pair=[folder/name for name in restart_names(start)]
                restart_check(pair,start)
                archive=root/f'nwm/outputs/{domain}/nrt/hourly'/start.strftime('%Y/%m/%Y%m%d.CHRTOUT_DOMAIN1')
                receipt=read(str(archive)+'.archive.json')
                if receipt.get('status')!='passed' or receipt.get('published_identity')!=identity(archive):
                    raise ValueError('Canonical model handoff output is stale')
                pins={}
                day=start
                while day<=end:
                    path=root/f'forcing/outputs/{domain}/nrt/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
                    audit=read(str(path)+'.subset.json')
                    if (audit.get('status')!='passed' or not audit.get('retained_values_exact_match')
                            or audit.get('missing_active_values')!=0 or audit.get('output_identity')!=identity(path)
                            or audit.get('source_identity')!=identity(Path(audit['source']))):
                        raise ValueError(f'Unaccepted forcing: {path}')
                    with Dataset(path) as ds:
                        times=num2date(ds['time'][:],ds['time'].units,only_use_cftime_datetimes=False)
                        required=1 if day==end else 24
                        if len(times)<required or list(times[:required])!=[day+timedelta(hours=h) for h in range(required)]:
                            raise ValueError('Forcing timestamps incomplete')
                    pins[str(path)]=identity(path)
                    day+=timedelta(days=1)
                gate=read(root/f'nwm/status/aligned_fourfield_nrt_v1/november/{domain}.json')
                warm=read(gate['handoff_test'])
                if (gate.get('status')!='passed' or gate.get('restart_equivalence')!='passed'
                        or warm.get('status')!='passed' or warm.get('restart_equivalence')!='passed'):
                    raise ValueError('Warm restart/archive handoff not accepted')
                mask=read(root/f'nwm/static/domains/{domain}/manifest.json')['mask_sha256']
                gate.update(policy='aligned_daily_handoff_v1',domain=domain,end=str(start),
                    mask_sha256=mask,history_acceptance=str(history.relative_to(root)),
                    history_sha256=hashlib.sha256(history.read_bytes()).hexdigest(),
                    promotion=str(promotion.relative_to(root)),
                    canonical_restart_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in pair})
                gate_path=work/f'{domain}-handoff.json';atomic_json(gate_path,gate)
                old.update(canonical_handoff=str(gate_path.relative_to(root)),
                    archive_gate=str(gate_path.relative_to(root)),mpi_ranks=row['ranks'],
                    daily_acceptance=f"nwm/runs/{domain}/nrt/cycles/job-{row['test_job']}/cycle.json",
                    catchup_acceptance={'report':f"nwm/runs/{domain}/nrt/cycles/job-{row['catchup_job']}/cycle.json",
                        'job_id':row['catchup_job'],'start':str(start),'end':str(end)})
                configs[config_path]=old
                report['domains'][domain]={'status':'passed','previous_forcing_records':checked,
                    'start':str(start),'end':str(end),'forcing_pins':pins,'handoff':str(gate_path)}
            for path,config in configs.items():atomic_json(path,config)
        else:
            for domain,row in plan['domains'].items():
                results={}
                for kind in ('test','catchup'):
                    path=root/f"nwm/runs/{domain}/nrt/cycles/job-{row[kind+'_job']}/cycle.json"
                    record=read(path)
                    if record.get('status')!='complete' or not record.get('journal'):
                        raise ValueError(f'{domain} {kind} incomplete: {record.get("error", record.get("status"))}')
                    transaction=read(record['journal'])
                    if (record.get('status')!='complete' or record.get('rst_typ')!=1
                            or record.get('domain')!=domain or transaction.get('status')!='complete'
                            or len(transaction['files'])!=record.get('published_files')):
                        raise ValueError(f'{domain} {kind} publication not accepted')
                    if kind=='test' and record.get('daily_checkpoint_continuation')!='passed':
                        raise ValueError('Restart continuation test failed')
                    if kind=='catchup' and (record.get('test') or record['end']!=plan['end']):
                        raise ValueError('Catch-up endpoint mismatch')
                    results[kind]={'status':'passed','report':str(path),'end':record['end']}
                report['domains'][domain]=results
        report['status']='passed'
    except BaseException as error:
        report.update(status='failed',error=str(error))
        raise
    finally:atomic_json(work/f'{args.stage}.json',report)


if __name__=='__main__':main()
