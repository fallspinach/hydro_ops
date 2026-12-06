"""Isolated full-April publication, summary and subset acceptance rehearsal."""
import argparse
import json
import os
import shutil
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from backfill_cnrfc_forcing import digest, process
from backfill_cnrfc_forcing import identity as subset_identity
from backfill_forcing_summaries import audited
from netCDF4 import Dataset

from hydro_ops.forcing.aligned_nrt import snapshot
from hydro_ops.forcing.model_interval import load_forcing_reducers
from hydro_ops.forcing.nrt_cycle import day_path, identity, transfer
from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.forcing.temporal_summary import summarize, summary_path


def reduce_day(args):
    source, output, day, reducers, names, units = args
    return summarize(source, output, day, day+timedelta(days=1), reducers, names, units,
                     domain='conus', stream='retro', skip_existing=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--stage', required=True, choices=('preflight', 'downstream'))
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT']).resolve()
    work = args.workspace.resolve()
    work.relative_to(root/'forcing/work')
    selection = json.loads((work/'selection.json').read_text())
    report = {'status':'running', 'production_modified':False, 'cron_enabled':False,
              'job_id':os.environ['SLURM_JOB_ID'], 'stage':args.stage}
    output = work/'publication/conus/retro'
    try:
        if args.stage == 'preflight':
            boundary = day_path(root/'forcing/outputs/conus/retro/hourly', date(2026,4,18))
            audited(boundary, 'retro')
            paths = [boundary]
            for d in range(1,18):
                p = summary_path(root/'forcing/outputs/conus/retro/daily', date(2026,4,d))
                with Dataset(p) as ds:
                    if (getattr(ds,'aggregation_sample_count',0)!=24
                            or getattr(ds,'aggregation_algorithm','')!='utc_endpoint_summary_v2'):
                        raise ValueError(f'Unaccepted monthly context: {p}')
                paths.append(p)
            report.update(pins=snapshot(paths), boundary=str(boundary),
                          old_daily=[str(p) for p in paths[1:]])
        else:
            pre = json.loads((work/'preflight.json').read_text())
            if pre['status']!='passed' or snapshot(pre['pins'])!=pre['pins']:
                raise ValueError('Historical boundary/summary context changed')
            candidates = {}
            input_pins = {}
            for directory in map(Path,selection['cases']):
                audit = json.loads((directory/'audit.json').read_text())
                built = json.loads((directory/'build.json').read_text())
                if audit['status']!='passed' or built['status']!='passed' or snapshot(built['pins'])!=built['pins']:
                    raise ValueError(f'Candidate not currently accepted: {directory}')
                inputs = json.loads((directory/'prepare.json').read_text())
                if snapshot(inputs['pins'])!=inputs['pins']:
                    raise ValueError('Frozen candidate inputs changed')
                input_pins.update(inputs['pins'])
                input_pins.update(built['pins'])
                c = json.loads(Path(built['candidate_report']).read_text())
                for row in c['files']:
                    stamp = Path(row['candidate']).name[:8]
                    day = date.fromisoformat(f'{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}')
                    if day in candidates:
                        raise ValueError('Duplicate candidate day')
                    candidates[day] = Path(row['candidate'])
            expected = {date(2026,4,19)+timedelta(days=i) for i in range(13)}
            if set(candidates)!=expected:
                raise ValueError('Incomplete stable April extension/May 1 boundary')
            scratch=Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}")
            scratch.mkdir(parents=True,exist_ok=True)
            published=[]
            for day,source in sorted(candidates.items()):
                destination=day_path(output/'hourly',day)
                receipt_path=Path(str(destination)+'.manifest.json')
                signature=snapshot([source])
                old=json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
                if not (old.get('status')=='passed' and old.get('source_identity')==signature
                        and old.get('published_identity')==identity(destination)):
                    staged=scratch/destination.name
                    shutil.copyfile(source,staged)
                    with Dataset(staged,'r+') as ds:
                        ds.prism_reconciliation_accepted='true'
                        ds.prism_precipitation_revision='stable'
                        ds.prism_interval_end_hours='13-12 UTC'
                        ds.publication_scope='isolated_monthly_commissioning'
                    checksum=transfer(staged,destination)
                    atomic_json(receipt_path,{'status':'passed','source_identity':signature,
                        'published_identity':identity(destination),'sha256':checksum,
                        'production_modified':False,'scope':'isolated_monthly_commissioning'})
                    staged.unlink()
                published.append(destination)
            # Second publication pass must skip every identity-current output.
            before=snapshot(published)
            for day,source in candidates.items():
                destination=day_path(output/'hourly',day)
                receipt=json.loads(Path(str(destination)+'.manifest.json').read_text())
                if receipt['source_identity']!=snapshot([source]) or receipt['published_identity']!=identity(destination):
                    raise ValueError('Publication repeat is stale')
            boundary=Path(pre['boundary'])
            link=day_path(output/'hourly',date(2026,4,18));link.parent.mkdir(parents=True,exist_ok=True)
            if not link.exists():link.symlink_to(boundary)
            for source in map(Path,pre['old_daily']):
                link=output/'daily'/source.relative_to(root/'forcing/outputs/conus/retro/daily')
                link.parent.mkdir(parents=True,exist_ok=True)
                if not link.exists():link.symlink_to(source)
            reducers,names,units=load_forcing_reducers(root/'config/forcing_daily_reducers.toml')
            daily=[summary_path(output/'daily',date(2026,4,d)) for d in range(18,31)]
            tasks=[(output/'hourly',p,date(2026,4,d),reducers,names,units) for d,p in zip(range(18,31),daily,strict=True)]
            with ProcessPoolExecutor(max_workers=2) as pool:
                list(pool.map(reduce_day,tasks))
                daily_before=snapshot(daily)
                repeated=list(pool.map(reduce_day,tasks))
            if any(r['status']!='unchanged' for r in repeated) or snapshot(daily)!=daily_before:
                raise ValueError('Daily summary repeat changed files')
            monthly=summary_path(output/'monthly',date(2026,4,1),monthly=True)
            for attempt in range(2):
                r=summarize(output/'daily',monthly,date(2026,4,1),date(2026,5,1),
                    reducers,names,units,from_daily=True,domain='conus',stream='retro',skip_existing=True)
                if attempt and r['status']!='unchanged':raise ValueError('Monthly repeat changed output')
            subset_tasks=[]
            for source in published+daily+[monthly]:
                for domain in ('cnrfc','ucrb','b120','yampa'):
                    mask=root/f'nwm/static/domains/{domain}/parameters/domain_masks.nc'
                    target=work/f'publication/{domain}/retro'/source.relative_to(output)
                    subset_tasks.append((source,target,mask,digest(mask),scratch,subset_identity(source)))
            with ProcessPoolExecutor(max_workers=8) as pool:
                results=list(pool.map(process,subset_tasks))
                if any(r['status'] not in ('published','skipped') for r in results):raise ValueError('Subset failed')
                repeated=list(pool.map(process,subset_tasks))
                if any(r['status']!='skipped' for r in repeated):raise ValueError('Subset repeat changed output')
            for task in subset_tasks:
                receipt=json.loads(Path(str(task[1])+'.subset.json').read_text())
                if not receipt['retained_values_exact_match'] or receipt['missing_active_values']!=0:
                    raise ValueError('Subset value/coverage acceptance failed')
            if snapshot(input_pins)!=input_pins or snapshot(pre['pins'])!=pre['pins'] or snapshot(published)!=before:
                raise ValueError('Accepted inputs changed during downstream work')
            report.update(hourly_days=13,daily_days=13,monthly='2026-04',subsets=len(subset_tasks),
                repeat_unchanged=True,publication_root=str(work/'publication'),
                next_gate='Review stable-stream publication/cleanup integration before live activation')
        report['status']='passed'
    except BaseException as error:
        report.update(status='failed',error=str(error))
        raise
    finally:
        atomic_json(work/f'{args.stage}.json',report)


if __name__=='__main__':
    main()
