"""Recompute revised/extended routing months and assemble an isolated NRT candidate."""
import calendar
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, num2date
from pilot_cnrfc_basin_runoff import write_series

from hydro_ops.basin_updates import canonical_nrt_receipt
from hydro_ops.routing_updates import affected_months
from hydro_ops.web.globus_transfer import atomic_json, digest

FIELDS=('surface_local_inflow_unscaled','groundwater_local_inflow_unscaled',
        'total_local_inflow_unscaled','total_local_inflow')


def stage(root, published, out, end_date):
    out.mkdir(parents=True,exist_ok=False)
    routing=json.loads((published/'routing-manifest.json').read_text())
    names=json.loads((published/'manifest.json').read_text())['basin_ids']
    weights=root/routing['weights_path']
    if digest(weights)!=routing['weights_sha256']:
        raise ValueError('Changed routing weights require explicit rebuild')
    receipts=routing.get('input_receipts')
    if receipts is None:
        campaign=root/routing['source_campaign']
        plan=json.loads((campaign/'plan.json').read_text())
        receipts=[i for e in plan['entries'] if e['stream']=='nrt'
                  for i in json.loads((Path(e['work'])/'report.json').read_text())['inputs']]
    receipts = [canonical_nrt_receipt(i) for i in receipts]
    receipts={i['path']:i for i in receipts}
    for item in routing['files']:
        if digest(published/item['filename'])!=item['sha256']:
            raise ValueError('Published routing checksum mismatch')
    with Dataset(published/'basin_local_inflow.hourly.nc') as ds:
        bounds=ds['time_bounds']; time=ds['time']
        a,b=num2date([bounds[0,0],bounds[-1,1]],time.units)
        start=datetime(a.year,a.month,a.day,tzinfo=UTC)
        old_stop=datetime(b.year,b.month,b.day,tzinfo=UTC)
        coverage=np.asarray(ds['mapped_area_fraction'][:]); factor=np.asarray(ds['coverage_adjustment_factor'][:])
        old={k:np.asarray(ds[k][:],dtype=float) for k in FIELDS}
    end=datetime.fromisoformat(end_date).replace(tzinfo=UTC)+timedelta(days=1)
    months=affected_months(list(receipts.values()),str(start.date()),str((old_stop-timedelta(days=1)).date()),end_date)
    report={'status':'unchanged','months_recomputed':months,'daily_start':str(start.date()),'daily_end':end_date}
    if not months:
        atomic_json(out/'report.json',report)
        return None
    hours=int((end-start).total_seconds()/3600)
    fields={k:np.full((hours,len(names)),np.nan) for k in FIELDS}
    for k in FIELDS:
        fields[k][:len(old[k])]=old[k]
    for month in months:
        year,number=map(int,month.split('-'))
        first=max(start.date(),date(year,number,1))
        last=min(date.fromisoformat(end_date),date(year,number,calendar.monthrange(year,number)[1]))
        work=out/'months'/month
        plan={'entries':[{'stream':'nrt','year':year,'start_date':str(first),'end_date':str(last),'work':str(work)}],
              'weights':str(weights),'weights_sha256':routing['weights_sha256'],'basin_ids':names,
              'coverage':dict(zip(names,coverage.tolist(),strict=True)),
              'method':'sum(catchment-cell weight * basin cell-overlap fraction)'}
        path=out/(month+'-plan.json')
        atomic_json(path,plan)
        env={**os.environ,'SLURM_ARRAY_TASK_ID':'0'}
        subprocess.run([sys.executable,'bin/extract_cnrfc_local_inflow_year.py',str(path)],cwd=root,env=env,check=True)
        child=json.loads((work/'report.json').read_text())
        if child['status']!='extraction_audit_passed':
            raise ValueError('Routing month failed validation')
        receipts.update({i['path']:i for i in child['inputs']})
        offset=(first-start.date()).days*24
        length=(last-first).days*24+24
        with Dataset(work/'basin_local_inflow.hourly.nc') as ds:
            if list(ds['basin_id'][:])!=names:
                raise ValueError('Basin order changed')
            for k in FIELDS:
                fields[k][offset:offset+length]=ds[k][:]
    files=[]
    for resolution in ('hourly','daily','monthly'):
        if resolution=='hourly':
            starts=[start+timedelta(hours=i) for i in range(hours)]
            ends=[t+timedelta(hours=1) for t in starts]
            reduced=fields
        elif resolution=='daily':
            starts=[start+timedelta(days=i) for i in range(hours//24)]
            ends=[t+timedelta(days=1) for t in starts]
            reduced={k:v.reshape(-1,24,len(names)).mean(axis=1) for k,v in fields.items()}
        else:
            starts=[]; ends=[]
            for year in range(start.year,end.year+1):
                for month in range(1,13):
                    a=datetime(year,month,1,tzinfo=UTC)
                    b=a+timedelta(days=calendar.monthrange(year,month)[1])
                    if start<=a and b<=end:
                        starts.append(a); ends.append(b)
            reduced={k:np.array([v[int((a-start).total_seconds()/3600):int((b-start).total_seconds()/3600)].mean(axis=0)
                                for a,b in zip(starts,ends,strict=True)]) for k,v in fields.items()}
        path=out/f'basin_local_inflow.{resolution}.nc'
        if not starts:
            raise ValueError('No complete monthly routing record')
        for values in reduced.values():
            if not np.isfinite(values).all():
                raise ValueError('Missing routing values')
        np.testing.assert_allclose(reduced['total_local_inflow'],reduced['total_local_inflow_unscaled']*factor,rtol=3e-7,atol=1e-6)
        write_series(path,names,starts,ends,reduced,resolution)
        with Dataset(path,'a') as ds:
            ds.coverage_policy='Preserve unscaled total for publication; scaled estimate = unscaled / mapped area fraction'
            ds.createVariable('mapped_area_fraction','f8',('basin',))[:]=coverage
            ds.createVariable('coverage_adjustment_factor','f8',('basin',))[:]=factor
            ds['mapped_area_fraction'].units='1'; ds['coverage_adjustment_factor'].units='1'
        stat=path.stat()
        files.append({'filename':path.name,'sha256':digest(path),'records':len(starts),
                      'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'time_bounds':[str(starts[0]),str(ends[-1])]})
    for item in receipts.values():
        stat=Path(item['path']).stat()
        if stat.st_size!=item['size'] or stat.st_mtime_ns!=item['mtime_ns']:
            raise ValueError('Routing sources changed during update')
    report['status']='audit_passed'
    atomic_json(out/'routing-assembly-audit.json',report)
    atomic_json(out/'routing-manifest.json',{**routing,'files':files,'input_receipts':list(receipts.values()),
                 'assembly_audit_sha256':digest(out/'routing-assembly-audit.json'),
                 'last_update_campaign':str(out.relative_to(root)),'automatic_routing_updates_enabled':True})
    atomic_json(out/'report.json',report)
    return out
