"""Launch ready domains after accepted aligned forcing and latest-hour subsetting."""
import argparse
import json
import os
from pathlib import Path

from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.web.schedule import submit_if_enabled as submit_web
from hydro_ops.wrf_hydro.nrt_schedule import submit_if_enabled


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--forcing-state',type=Path,required=True)
    parser.add_argument('--dependencies',nargs=2,required=True)
    args=parser.parse_args()
    root=Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    args.forcing_state.resolve().relative_to(root/'forcing/work')
    state=json.loads(args.forcing_state.read_text())
    if state.get('status')!='completed' or any(t['status']!='accepted' for t in state['tasks'].values()):
        raise ValueError('Daily forcing campaign has not passed all acceptance stages')
    report={'status':'running','forcing_state':str(args.forcing_state),
            'forcing_job':args.dependencies[0], 'cycle':'daily', 'stream':'nrt', 'domains':{}}
    for domain in ('cnrfc','ucrb','b120','yampa'):
        try:
            report['domains'][domain]=submit_if_enabled(root,args.dependencies,domain)
        except Exception as error:  # noqa: BLE001 -- preserve independent domain progression
            report['domains'][domain]={'status':'failed','error':str(error)}
    try:
        report['web_publication']=submit_web(root,report,os.environ['SLURM_JOB_ID'])
    except Exception as error:  # noqa: BLE001 -- preserve submitted models if web scheduling fails
        report['web_publication']={'status':'failed','error':str(error)}
    report['status']='failed' if any(r['status']=='failed' for r in report['domains'].values()) else 'completed'
    atomic_json(root/f"nwm/status/daily-launch-{os.environ['SLURM_JOB_ID']}.json",report)
    if report['status']=='failed':raise RuntimeError('Some model submissions failed; see domain report')


if __name__=='__main__':main()
