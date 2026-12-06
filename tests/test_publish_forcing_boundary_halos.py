import importlib
import json
import sys
from pathlib import Path


def test_halo_publication_metadata_and_resumption(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    m=importlib.import_module('publish_forcing_boundary_halos')
    consumer=importlib.import_module('backfill_forcing_summaries')
    monkeypatch.setenv('HYDRO_OPS_PROJECT_ROOT',str(tmp_path))
    monkeypatch.setenv('SLURM_JOB_USER','test')
    monkeypatch.setenv('SLURM_JOB_ID','1')
    # Keep scratch in the test filesystem.
    original_path=m.Path
    monkeypatch.setattr(m,'Path',lambda p: tmp_path/'scratch' if str(p).startswith('/scratch/') else original_path(p))
    target=tmp_path/'forcing/outputs/conus/nrt/hourly/2026/04/20260418.LDASIN_DOMAIN1'
    target.parent.mkdir(parents=True);target.write_bytes(b'old')
    candidate=tmp_path/'forcing/work/test/20260418.LDASIN_DOMAIN1'
    candidate.parent.mkdir(parents=True);candidate.write_bytes(b'new')
    mask=candidate.parent/'mask';mask.write_bytes(b'mask')
    m.atomic_json(Path(str(target)+'.manifest.json'),{'compression':2})
    m.atomic_json(Path(str(target)+'.nrt-receipt.json'),{'status':'passed','complete_day':True,
        'published_identity':m.identity(target),'sha256':m.digest(target),'combined_repair':{'old':True}})
    for domain in ('cnrfc','ucrb','b120','yampa'):
        child=tmp_path/f'forcing/outputs/{domain}/nrt/hourly/2026/04'/target.name
        child.parent.mkdir(parents=True);child.write_bytes(b'child')
    gate_path=candidate.parent/'gate.json'
    gate={'status':'passed_isolated_halo_joins','pairs':[{'audit':{'accepted':True}}],
        'halos':[{'candidate':str(candidate),'original':str(target),
        'candidate_identity':list(m.fingerprint(candidate)),'old_identity':list(m.fingerprint(target)),
        'candidate_sha256':m.digest(candidate),'window':'2026-04-19',
        'changed_fields':['RAINRATE'],'hours':list(range(13,24)),
        'unchanged_fields_and_outside_hours_verified':True}],
        'candidate_identities':{},'original_identities':{},
        'static_envelope_checks':{str(target):{'policy':'nldas2_seven_met_static_envelope_v4',
        'input_identity':list(m.fingerprint(candidate)),'missing_active_values':0,'valid_outside_mask':0,
        'mask':str(mask),'mask_file_sha256':m.digest(mask)}}}
    m.atomic_json(gate_path,gate)
    out=tmp_path/'forcing/work/release'
    monkeypatch.setattr(sys,'argv',['publish','--gate',str(gate_path),'--work-dir',str(out)])
    monkeypatch.setattr(m,'prepare_candidate',lambda source,*a:source)
    monkeypatch.setattr(m,'acquire_locks',lambda *a,**kw:None)
    monkeypatch.setattr(m,'publish_subsets',lambda *a,**kw:{'mock':'passed'})
    m.main()
    assert target.read_bytes()==b'new'
    assert consumer.audited(target,'nrt')==m.identity(target)
    assert (out/'originals'/target.name).read_bytes()==b'old'
    before=target.stat().st_ino
    m.main()
    assert target.stat().st_ino==before
    receipt=json.loads(Path(str(target)+'.nrt-receipt.json').read_text())
    assert 'combined_repair' not in receipt and receipt['rain_repair']['changed_hours']==list(range(13,24))
    assert receipt['derived_products_pending']


def test_prepared_metadata_preserves_all_eight_payloads(tmp_path, monkeypatch):
    from netCDF4 import Dataset

    from hydro_ops.forcing.combined_repair_release import PREPARED_STATE, verify_payloads
    from hydro_ops.forcing.rain_repair_writer import FIELDS
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    m=importlib.import_module('publish_forcing_boundary_halos')
    source=tmp_path/'source.nc'
    with Dataset(source,'w') as ds:
        ds.createDimension('time',2);ds.createDimension('y',2);ds.createDimension('x',2)
        ds.createVariable('time','i4',('time',))[:]=[0,1]
        for name in FIELDS:
            ds.createVariable(name,'f4',('time','y','x'),zlib=True)[:]=1
        ds.boundary_halo_status='isolated_candidate_not_accepted_for_production'
    out=tmp_path/'out';out.mkdir();scratch=tmp_path/'scratch';scratch.mkdir()
    target=m.prepare_candidate(source,out,scratch)
    verify_payloads(source,target)
    with Dataset(target) as ds: assert ds.boundary_halo_status==PREPARED_STATE
    with Dataset(source) as ds: assert ds.boundary_halo_status.startswith('isolated')
    assert m.prepare_candidate(source,out,scratch)==target
