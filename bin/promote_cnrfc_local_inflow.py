"""Add audited routing series to gridded collections with an atomic version switch."""
import fcntl
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from netCDF4 import Dataset, num2date

from hydro_ops.atomic_collection import switch_publication
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    campaign = Path(sys.argv[1]).resolve()
    plan = json.loads((campaign/'plan.json').read_text())
    audit_path = campaign/'assembly-audit.json'
    audit = json.loads(audit_path.read_text())
    if audit['status'] != 'consolidated_audit_passed' or not audit['unscaled_totals_preserved']:
        raise ValueError('Routing consolidation not accepted')
    weights = root/plan['weights']
    geometry = json.loads((weights.parent/'report.json').read_text())['source_sha256']
    if digest(weights) != plan['weights_sha256']:
        raise ValueError('Weights changed')
    static=root/'timeseries/static/cnrfc/forecast_basins/routing_weights'
    if not static.exists():
        staged=Path(tempfile.mkdtemp(prefix='.routing-weights-',dir=static.parent))
        shutil.copy2(weights,staged/weights.name)
        shutil.copy2(weights.parent/'report.json',staged/'audit.json')
        if digest(staged/weights.name)!=plan['weights_sha256']:
            raise ValueError('Weight copy changed')
        os.rename(staged,static)
    elif digest(static/weights.name)!=plan['weights_sha256']:
        raise ValueError('Different published routing weights')
    report = {'status':'running','streams':{}}
    for stream in ('retro','nrt'):
        destination = root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins'
        with (root/f'timeseries/work/cnrfc-{stream}-forecast-basins.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
            previous = json.loads((destination/'manifest.json').read_text())
            if previous['source_geometry_sha256'] != geometry or previous['basin_ids'] != plan['basin_ids']:
                raise ValueError('Grid/routing basin identity mismatch')
            if (destination/'routing-manifest.json').exists():
                existing=json.loads((destination/'routing-manifest.json').read_text())
                if existing['assembly_audit_sha256'] != digest(audit_path):
                    raise ValueError('Different routing publication exists')
                for item in existing['files']:
                    if digest(destination/item['filename']) != item['sha256']:
                        raise ValueError('Existing routing file changed')
                report['streams'][stream]={'status':'already_published'}
                continue
            stage=Path(tempfile.mkdtemp(prefix='.forecast_basins-routing-',dir=destination.parent))
            for item in previous['files']:
                source=root/item['path']
                if digest(source)!=item['sha256']:
                    raise ValueError('Gridded publication changed')
            for source in destination.iterdir():
                if not source.is_file():
                    raise ValueError('Unexpected publication entry')
                if source.name!='manifest.json':
                    os.link(source,stage/source.name)
            files=[]
            for item in audit['files']:
                if item['stream']!=stream:
                    continue
                source=root/item['path']
                if digest(source)!=item['sha256']:
                    raise ValueError('Routing source checksum mismatch')
                target=stage/source.name
                shutil.copy2(source,target)
                if digest(target)!=item['sha256']:
                    raise ValueError('Routing copy checksum mismatch')
                with Dataset(target) as ds:
                    if list(ds['basin_id'][:])!=previous['basin_ids']:
                        raise ValueError('Basin order mismatch')
                    for variable in ('total_local_inflow_unscaled','total_local_inflow',
                                     'mapped_area_fraction','coverage_adjustment_factor'):
                        if variable not in ds.variables:
                            raise ValueError('Missing routing metadata/variables')
                    bounds=ds['time_bounds']; time=ds['time']
                    interval=[str(num2date(bounds[0,0],time.units)),str(num2date(bounds[-1,1],time.units))]
                stat=target.stat()
                files.append({'filename':target.name,'sha256':item['sha256'],'records':item['records'],
                              'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'time_bounds':interval})
            if len(files)!=3:
                raise ValueError('Incomplete routing resolutions')
            routing={'status':'accepted','files':files,'source_campaign':str(campaign.relative_to(root)),
                     'assembly_audit_sha256':digest(audit_path),'weights_sha256':plan['weights_sha256'],
                     'weights_path':str((static/weights.name).relative_to(root)),
                     'source_geometry_sha256':geometry,'web_default_variable':'total_local_inflow_unscaled',
                     'scaled_estimate_variable':'total_local_inflow','coverage_variable':'mapped_area_fraction',
                     'units':'m3 s-1','daily_monthly_method':'time mean',
                     'scaling_caveat':'Inverse-coverage estimate assumes equal runoff per unit area in unmapped areas; may be inaccurate for lakes and endorheic areas.',
                     'automatic_routing_updates_enabled':False}
            atomic_json(stage/'routing-manifest.json',routing)
            shutil.copy2(audit_path,stage/'routing-assembly-audit.json')
            manifest={**previous,'routing_local_inflow_included':True,'routing_manifest':'routing-manifest.json',
                      'web_default_local_inflow':'total_local_inflow_unscaled',
                      'published_at':datetime.now(UTC).isoformat(),
                      'previous_manifest_sha256':digest(destination/'manifest.json'),
                      'retained_previous_directory':str(destination.resolve().relative_to(root))}
            atomic_json(stage/'manifest.json',manifest)
            for entry in plan['entries']:
                if entry['stream']!=stream:
                    continue
                annual=json.loads((Path(entry['work'])/'report.json').read_text())
                for item in annual['inputs']:
                    stat=Path(item['path']).stat()
                    if stat.st_size!=item['size'] or stat.st_mtime_ns!=item['mtime_ns']:
                        raise ValueError('Routing source revised since extraction')
            switch_publication(stage,destination)
            report['streams'][stream]={'status':'published','files':len(files),'destination':str(destination.relative_to(root))}
            atomic_json(campaign/'promotion.json',report)
    report['status']='complete'
    atomic_json(campaign/'promotion.json',report)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
