from pathlib import Path

import pytest
from test_nwm_forcing_coordinator import load_script

from hydro_ops.forcing.campaign_controller import validate
from hydro_ops.forcing.repair_schedule import ready_tasks


def test_representatives_gate_parallel_shared_node_rendering(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    module=load_script('rebuild_web_climatology.py')
    tasks=[]
    for domain in ('cnrfc','ucrb'):
        for product,resolution in [('forcing','monthly'),('nwm','daily')]+[('forcing','daily')]*40:
            tasks.append({'domain':domain,'items':[{'product':product,'resolution':resolution}]})
    spec={'tasks':tasks,'processing':{'codeSha256':{}}}
    plan=module.rendering_plan(tmp_path,spec,256)
    definitions=validate(plan)
    assert plan['cpu_limit']==256 and plan['stage_limits']=={'render':32}
    assert all(t['cpus']==8 and t['scratch_gb']==16 for t in plan['tasks'])
    representatives={t['key'] for t in plan['tasks'] if not t['required']}
    assert len(representatives)==4
    initial=ready_tasks(definitions,set(),set(),256,plan['stage_limits'])
    assert set(initial)==representatives
    following=ready_tasks(definitions,representatives,set(),256,plan['stage_limits'])
    assert len(following)==32 and sum(t.cpus for t in definitions if t.key in following)==256
    assert all(t['acceptance'][0]['equals']=={'status':'passed'} for t in plan['tasks'])
    with pytest.raises(ValueError):module.rendering_plan(tmp_path,spec,512)
