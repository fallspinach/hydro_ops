"""Exercise gridded replacement with real routing companions in an isolated root."""
import json
import os
import shutil
from pathlib import Path

from promote_basin_grid_history import promote

from hydro_ops.basin_publication import hourly_forcing_companions, routing_companions
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root=Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    live=root/'timeseries/outputs/cnrfc/nrt/forecast_basins'
    # Pin the immutable version so concurrent publication cannot change this test's inputs.
    pinned=live.resolve()
    manifest=json.loads((pinned/'manifest.json').read_text())
    sandbox=root/'timeseries/work'/('routing-preservation-test-'+os.environ['SLURM_JOB_ID'])
    sandbox.mkdir(parents=True,exist_ok=False)
    relative=Path('timeseries/outputs/cnrfc/nrt')
    version=sandbox/relative/'.initial'
    version.parent.mkdir(parents=True)
    shutil.copytree(pinned,version,copy_function=os.link)
    destination=sandbox/relative/'forecast_basins'
    destination.symlink_to('.initial',target_is_directory=True)
    static=Path('timeseries/static/cnrfc/forecast_basins')
    shutil.copytree(root/static,sandbox/static,copy_function=os.link)
    campaign=sandbox/'candidate'
    campaign.mkdir()
    previous=root/manifest['source_campaign']
    for name in ('plan.json','assembly-audit.json'):
        shutil.copy2(previous/name,campaign/name)
    original_hash=digest(destination/'manifest.json')
    names=routing_companions(destination)+hourly_forcing_companions(destination)
    before={name:(destination/name).stat().st_ino for name in names}
    promote(sandbox,campaign,execute=True,expected_manifest_sha256=original_hash)
    new=json.loads((destination/'manifest.json').read_text())
    assert new['routing_local_inflow_included']
    assert new['web_default_local_inflow']=='total_local_inflow_unscaled'
    assert routing_companions(destination)+hourly_forcing_companions(destination)==names
    assert all((destination/name).stat().st_ino==inode for name,inode in before.items())
    routing=json.loads((destination/'routing-manifest.json').read_text())
    for item in routing['files']:
        assert digest(destination/item['filename'])==item['sha256']
    for item in new['files']:
        assert digest(sandbox/item['path'])==item['sha256']
    assert digest(pinned/'manifest.json')==original_hash
    atomic_json(sandbox/'report.json',{'status':'passed','live_publication_modified':False,
                 'routing_files_preserved_without_recopy':names,'web_default':'total_local_inflow_unscaled'})
    print(sandbox,flush=True)


if __name__=='__main__':
    main()
