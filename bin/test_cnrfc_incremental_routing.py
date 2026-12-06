"""Real-data routing replay tests; never modify live model or publication files."""
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np
from netCDF4 import Dataset
from stage_cnrfc_routing_update import FIELDS, stage

from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root=Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    live=(root/'timeseries/outputs/cnrfc/nrt/forecast_basins').resolve()
    original=json.loads((live/'routing-manifest.json').read_text())
    out=root/'timeseries/work'/('routing-incremental-test-'+os.environ['SLURM_JOB_ID'])
    out.mkdir(parents=True,exist_ok=False)
    report={'status':'running','production_modified':False,'cases':{}}
    atomic_json(out/'report.json',report)
    for name in ('no-change','revision','extension'):
        started=time.monotonic()
        fixture=out/(name+'-input')
        fixture.mkdir()
        metadata=json.loads(json.dumps(original))
        shutil.copy2(live/'manifest.json',fixture/'manifest.json')
        for item in metadata['files']:
            source=live/item['filename']; destination=fixture/item['filename']
            cut=24 if '.hourly.' in source.name else 1 if '.daily.' in source.name else 0
            if name=='extension' and cut:
                with Dataset(source) as old, Dataset(destination,'w') as new:
                    new.setncatts({k:old.getncattr(k) for k in old.ncattrs()})
                    count=len(old.dimensions['time'])-cut
                    for key,dim in old.dimensions.items():
                        new.createDimension(key,count if key=='time' else len(dim))
                    for key,var in old.variables.items():
                        opts={'fill_value':var.getncattr('_FillValue')} if '_FillValue' in var.ncattrs() else {}
                        v=new.createVariable(key,str if key=='basin_id' else var.dtype,var.dimensions,**opts)
                        v.setncatts({k:var.getncattr(k) for k in var.ncattrs() if k!='_FillValue'})
                        v[:]=var[:count] if 'time' in var.dimensions else var[:]
                stat=destination.stat()
                item.update(sha256=digest(destination),records=count,size=stat.st_size,mtime_ns=stat.st_mtime_ns)
            else:
                os.link(source,destination)
        if name=='revision':
            plan=json.loads((root/original['source_campaign']/'plan.json').read_text())
            inputs=[i for e in plan['entries'] if e['stream']=='nrt'
                    for i in json.loads((Path(e['work'])/'report.json').read_text())['inputs']]
            metadata['input_receipts']=inputs
            changed=[i for i in inputs if Path(i['path']).name.startswith('20260515.')]
            assert changed
            for item in changed:
                item['mtime_ns']-=1
        atomic_json(fixture/'routing-manifest.json',metadata)
        candidate=stage(root,fixture,out/name,'2026-11-15')
        case=json.loads((out/name/'report.json').read_text())
        expected=[] if name=='no-change' else ['2026-05'] if name=='revision' else ['2026-11']
        assert case['months_recomputed']==expected
        if name=='no-change':
            assert candidate is None
        else:
            for resolution in ('hourly','daily','monthly'):
                filename=f'basin_local_inflow.{resolution}.nc'
                with Dataset(candidate/filename) as new, Dataset(live/filename) as old:
                    for key in (*FIELDS,'time','time_bounds','mapped_area_fraction','coverage_adjustment_factor'):
                        np.testing.assert_allclose(new[key][:],old[key][:],rtol=1e-6,atol=1e-5)
        report['cases'][name]={'status':'passed','seconds':time.monotonic()-started,'months_recomputed':expected}
        atomic_json(out/'report.json',report)
    for item in original['files']:
        assert digest(live/item['filename'])==item['sha256']
    report['status']='tests_passed'
    atomic_json(out/'report.json',report)
    print(out,flush=True)


if __name__=='__main__':
    main()
