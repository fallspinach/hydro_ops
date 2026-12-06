"""Submit a two-day all-basin gate, then the full Retro/NRT routing extraction."""
import json
import os
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

from hydro_ops.basin_statistics import model_directory
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root = Path(__file__).resolve().parents[1]
    weights = root/'timeseries/work/cnrfc-spatialweights-5342387'
    audit = json.loads((weights/'report.json').read_text())
    if audit['status'] != 'all_basins_weights_complete_requires_review' or audit['incomplete_catchment_basins']:
        raise ValueError('Weights incomplete')
    path = weights/'basin_reach_weights_sparse.npz'
    if digest(path) != audit['weights_sha256']:
        raise ValueError('Weight checksum mismatch')
    campaign = root/'timeseries/work'/('cnrfc-local-inflow-history-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    campaign.mkdir(parents=True, exist_ok=False)
    entries = []
    for stream in ('retro','nrt'):
        manifest = json.loads((root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins/manifest.json').read_text())
        start,end = date.fromisoformat(manifest['daily_start']),date.fromisoformat(manifest['daily_end'])
        for year in range(start.year,end.year+1):
            entries.append({'stream':stream,'model_root':str(model_directory(root, stream)),'year':year,'start_date':str(max(start,date(year,1,1))),
                            'end_date':str(min(end,date(year,12,31))),'work':str(campaign/stream/str(year))})
    plan = {'entries':entries,'weights':str(path.relative_to(root)),'weights_sha256':audit['weights_sha256'],
            'basin_ids':sorted(audit['basins']),'coverage':{b:v['grid_mapped_area_fraction_estimate'] for b,v in audit['basins'].items()},
            'method':audit['method'],'coverage_policy':'all_basins_inverse_coverage_user_approved',
            'unscaled_totals_preserved':True,'max_cpus':512}
    atomic_json(campaign/'plan.json',plan)
    smoke = {**plan,'entries':[{'stream':'retro','model_root':str(model_directory(root, 'retro')),'year':2025,'start_date':'2025-04-01',
                              'end_date':'2025-04-02','work':str(campaign/'two-day-gate')}]}
    atomic_json(campaign/'gate-plan.json',smoke)
    env = dict(os.environ)
    if env.get('USER') == 'mpan':
        env.pop('SBATCH_RESERVATION',None)
    def submit(options, script, arguments):
        return subprocess.check_output(['sbatch','--parsable',*options,script,*arguments],cwd=root,env=env,text=True).strip().split(';')[0]
    gate = submit(['--array=0','--job-name=cnrfc-374-local-inflow-two-day-scaling-gate'],
                  'slurm/extract_cnrfc_local_inflow_year.sh',[str(campaign/'gate-plan.json')])
    history = submit(['--array=0-'+str(len(entries)-1)+'%16','--dependency=afterok:'+gate,'--kill-on-invalid-dep=yes'],
                     'slurm/extract_cnrfc_local_inflow_year.sh',[str(campaign/'plan.json')])
    atomic_json(campaign/'jobs.json',{'gate':gate,'history':history,'entries':len(entries),'maximum_cpus':512})
    print(campaign,gate,history,flush=True)


if __name__ == '__main__':
    main()
