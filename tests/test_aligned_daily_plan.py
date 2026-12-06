import json
from datetime import date

import pytest

from hydro_ops.forcing.aligned_daily_plan import blocks, monthly_targets, submit
from hydro_ops.forcing.campaign_controller import validate


def test_blocks_cover_once_and_preserve_monthly_boundary():
    spans = list(blocks(date(2026, 11, 22), date(2026, 12, 1)))
    assert spans == [
        (date(2026, 11, 22), date(2026, 11, 24)),
        (date(2026, 11, 25), date(2026, 11, 27)),
        (date(2026, 11, 28), date(2026, 11, 30)),
        (date(2026, 12, 1), date(2026, 12, 1)),
    ]
    assert monthly_targets(*spans[2]) == []
    assert monthly_targets(*spans[3]) == [date(2026, 11, 1)]
    with pytest.raises(ValueError):
        list(blocks(date(2026, 11, 1), date(2026, 12, 2)))


def test_plan_reuses_controller_and_serializes_publication(tmp_path, monkeypatch):
    gate = tmp_path / "forcing/work/nrt-live-daily-20261203/review.json"
    gate.parent.mkdir(parents=True)
    gate.write_text(json.dumps({"status": "passed"}))
    for name in [
        "bin/run_aligned_daily_stage.py",
        "bin/update_nwm_forcing.py",
        "config/nrt_gfs.toml",
        "config/prism_revision_policy.toml",
    ]:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("test")
    calls = []

    def submit_mock(command, **kwargs):
        calls.append((command, kwargs))
        return "1234\n"

    monkeypatch.setattr("subprocess.check_output", submit_mock)
    monkeypatch.setenv("SBATCH_RESERVATION", "must-not-inherit")
    workspace = tmp_path / "forcing/work/new"
    result = submit(tmp_path, workspace, date(2026, 11, 22), date(2026, 11, 25), "python")
    assert result["controller_job_id"] == "1234"
    plan = json.loads((workspace / "plan.json").read_text())
    validate(plan)
    assert len(plan["tasks"]) == 8
    assert plan["tasks"][4]["required"] == [plan["tasks"][3]["key"]]
    assert all(t["cpus"] <= 64 for t in plan["tasks"])
    assert "SBATCH_RESERVATION" not in calls[0][1]["env"]
    assert not result["model_runs"] and not result["cron_enabled"]


def test_submission_refuses_failed_gate_without_writing(tmp_path):
    gate = tmp_path / "forcing/work/nrt-live-daily-20261203/review.json"
    gate.parent.mkdir(parents=True)
    gate.write_text(json.dumps({"status": "failed"}))
    with pytest.raises(ValueError, match="Accepted"):
        submit(
            tmp_path,
            tmp_path / "forcing/work/new",
            date(2026, 11, 22),
            date(2026, 11, 22),
            "python",
        )
    assert not (tmp_path / "forcing/work/new").exists()


@pytest.mark.parametrize("hours", [1, 15, 24])
def test_summary_uses_accepted_next_midnight(tmp_path, hours):
    from netCDF4 import Dataset

    from hydro_ops.forcing.aligned_daily_plan import summary_end
    from hydro_ops.forcing.nrt_cycle import day_path, identity

    end = date(2026, 12, 3)
    assert summary_end(tmp_path, end) == date(2026, 12, 2)
    path = day_path(tmp_path / "forcing/outputs/conus/nrt/hourly", date(2026, 12, 4))
    path.parent.mkdir(parents=True)
    with Dataset(path, "w") as ds:
        ds.createDimension("time", hours)
        t = ds.createVariable("time", "f8", ("time",))
        t.units = "hours since 2026-12-04 00:00:00"
        t[:] = list(range(hours))
    receipt = path.with_name(path.name + ".nrt-receipt.json")
    receipt.write_text(json.dumps({"status": "passed", "published_identity": identity(path)}))
    assert summary_end(tmp_path, end) == end
    with Dataset(path, "a") as ds:
        ds["time"][:] = list(range(1, hours + 1))
    with pytest.raises(ValueError, match="stale"):
        summary_end(tmp_path, end)
    receipt.write_text(json.dumps({"status": "passed", "published_identity": identity(path)}))
    with pytest.raises(ValueError, match="midnight prefix"):
        summary_end(tmp_path, end)
