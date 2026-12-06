"""Audit annual local-inflow batches and consolidate each stream in bounded chunks."""
import json
import sys
from pathlib import Path

import numpy as np
from netCDF4 import Dataset

from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    plan_path = Path(sys.argv[1])
    plan = json.loads(plan_path.read_text())
    campaign = plan_path.parent if plan_path.name == 'plan.json' else plan_path.parent/plan_path.stem
    accepted = []
    for entry in plan['entries']:
        report = json.loads((Path(entry['work'])/'report.json').read_text())
        if report['status'] != 'extraction_audit_passed' or report['weights_sha256'] != plan['weights_sha256']:
            raise ValueError('Annual batch not accepted')
        for item in report['files']:
            if digest(Path(item['path'])) != item['sha256']:
                raise ValueError('Annual file changed')
        for item in report['inputs']:
            stat = Path(item['path']).stat()
            if stat.st_size != item['size'] or stat.st_mtime_ns != item['mtime_ns']:
                raise ValueError('Source revised after annual extraction')
        accepted.append((entry,report))
    files = []
    for stream in sorted({e['stream'] for e in plan['entries']}):
        for resolution in ('hourly','daily','monthly'):
            name = f'basin_local_inflow.{resolution}.nc'
            sources = [f for e,r in accepted if e['stream']==stream for f in r['files'] if Path(f['path']).name==name]
            if not sources:
                continue
            count = sum(f['records'] for f in sources)
            output = campaign/'time-series'/stream/name
            output.parent.mkdir(parents=True,exist_ok=True)
            temporary = output.with_suffix('.partial.nc')
            if output.exists() or temporary.exists():
                raise FileExistsError(output)
            with Dataset(sources[0]['path']) as template, Dataset(temporary,'w',clobber=False) as target:
                target.setncatts({k:template.getncattr(k) for k in template.ncattrs()})
                target.createDimension('time',count)
                target.createDimension('basin',len(plan['basin_ids']))
                target.createDimension('nv',2)
                for key,var in template.variables.items():
                    options = {'zlib':True,'complevel':2,'shuffle':True} if var.dimensions==('time','basin') else {}
                    if '_FillValue' in var.ncattrs():
                        options['fill_value']=var.getncattr('_FillValue')
                    new = target.createVariable(key,str if key=='basin_id' else var.dtype,var.dimensions,**options)
                    new.setncatts({k:var.getncattr(k) for k in var.ncattrs() if k!='_FillValue'})
                    if 'time' not in var.dimensions:
                        new[:]=var[:]
                offset, last_end = 0, None
                for item in sources:
                    with Dataset(item['path']) as source:
                        if list(source['basin_id'][:]) != plan['basin_ids']:
                            raise ValueError('Basin order changed')
                        for key in ('mapped_area_fraction','coverage_adjustment_factor'):
                            np.testing.assert_array_equal(source[key][:],target[key][:])
                        if source['time'].units != target['time'].units:
                            raise ValueError('Time encoding changed')
                        for begin in range(0,item['records'],744):
                            stop=min(begin+744,item['records'])
                            bounds=np.asarray(source['time_bounds'][begin:stop])
                            if last_end is not None and bounds[0,0]!=last_end:
                                raise ValueError('Time gap/overlap')
                            if np.any(bounds[:,1]<=bounds[:,0]) or not np.array_equal(bounds[1:,0],bounds[:-1,1]):
                                raise ValueError('Invalid time bounds')
                            np.testing.assert_array_equal(source['time'][begin:stop],bounds.mean(axis=1))
                            last_end=bounds[-1,1]
                            raw=np.asarray(source['total_local_inflow_unscaled'][begin:stop])
                            adjusted=np.asarray(source['total_local_inflow'][begin:stop])
                            np.testing.assert_allclose(adjusted,raw*source['coverage_adjustment_factor'][:],rtol=3e-7,atol=1e-6)
                            for key,var in source.variables.items():
                                if 'time' in var.dimensions:
                                    values=np.ma.asarray(var[begin:stop]).filled(np.nan)
                                    if not np.isfinite(values).all():
                                        raise ValueError('Missing values')
                                    target[key][offset+begin:offset+stop]=values
                    offset+=item['records']
                if offset!=count:
                    raise ValueError('Record count mismatch')
            temporary.replace(output)
            files.append({'path':str(output),'stream':stream,'records':count,'sha256':digest(output)})
    atomic_json(campaign/'assembly-audit.json',{'status':'consolidated_audit_passed','files':files,
                 'basins':len(plan['basin_ids']),'coverage_policy':plan['coverage_policy'],
                 'unscaled_totals_preserved':True,'production_modified':False})
    print(campaign/'time-series',flush=True)


if __name__=='__main__':
    main()
