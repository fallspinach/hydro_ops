import json

import pytest

from hydro_ops.basin_publication import hourly_forcing_companions, routing_companions


def test_hourly_companions(tmp_path):
    assert hourly_forcing_companions(tmp_path) == []
    path = tmp_path/'basin_forcing.hourly.nc'
    path.write_bytes(b'accepted')
    stat = path.stat()
    manifest = tmp_path/'hourly-forcing-manifest.json'
    manifest.write_text(json.dumps({'status': 'accepted', 'files': [
        {'filename': path.name, 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}]}))
    assert len(hourly_forcing_companions(tmp_path)) == 3
    path.write_bytes(b'changed')
    with pytest.raises(ValueError, match='changed'):
        hourly_forcing_companions(tmp_path)


def test_routing_companions_preserved_and_checked(tmp_path):
    assert routing_companions(tmp_path)==[]
    files=[]
    for resolution in ('hourly','daily','monthly'):
        p=tmp_path/f'basin_local_inflow.{resolution}.nc'
        p.write_bytes(b'fixture')
        stat=p.stat()
        files.append({'filename':p.name,'size':stat.st_size,'mtime_ns':stat.st_mtime_ns})
    (tmp_path/'routing-manifest.json').write_text(json.dumps({'status':'accepted',
         'web_default_variable':'total_local_inflow_unscaled','files':files}))
    assert len(routing_companions(tmp_path))==5
    p.write_bytes(b'changed content')
    with pytest.raises(ValueError,match='changed'):
        routing_companions(tmp_path)
