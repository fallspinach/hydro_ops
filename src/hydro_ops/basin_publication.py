"""Preserve independently updated routing companions during gridded publication."""
import json


def routing_companions(directory):
    metadata = directory/'routing-manifest.json'
    if not metadata.exists():
        return []
    report = json.loads(metadata.read_text())
    if report.get('status') != 'accepted' or report.get('web_default_variable') != 'total_local_inflow_unscaled':
        raise ValueError('Unrecognized routing publication')
    names = [item['filename'] for item in report['files']]
    expected = {f'basin_local_inflow.{r}.nc' for r in ('hourly','daily','monthly')}
    if len(names) != 3 or set(names) != expected:
        raise ValueError('Unexpected routing companion files')
    for item in report['files']:
        stat = (directory/item['filename']).stat()
        if stat.st_size != item['size'] or stat.st_mtime_ns != item['mtime_ns']:
            raise ValueError('Routing companion changed after acceptance')
    return ['routing-manifest.json', 'routing-assembly-audit.json', *names]


def hourly_forcing_companions(directory):
    path = directory/'hourly-forcing-manifest.json'
    if not path.exists():
        return []
    report = json.loads(path.read_text())
    if report.get('status') != 'accepted' or len(report.get('files', [])) != 1:
        raise ValueError('Unaccepted hourly forcing companion')
    item = report['files'][0]
    if item['filename'] != 'basin_forcing.hourly.nc':
        raise ValueError('Unexpected hourly forcing filename')
    stat = (directory/item['filename']).stat()
    if (stat.st_size, stat.st_mtime_ns) != (item['size'], item['mtime_ns']):
        raise ValueError('Hourly forcing companion changed after acceptance')
    return ['hourly-forcing-manifest.json', 'hourly-forcing-audit.json', item['filename']]
