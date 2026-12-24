"""T8-T9: the DAG's settings and structure. Skipped where Airflow is not installed (a normal laptop)."""

import datetime as dt
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("airflow")
import pendulum  # noqa: E402

DAG_FILE = Path(__file__).resolve().parents[1] / "dags" / "urbancart_daily.py"


@pytest.fixture(scope="module")
def module():
    spec = importlib.util.spec_from_file_location("urbancart_daily", DAG_FILE)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_settings(module):
    dag = module.dag
    assert dag.dag_id == "urbancart_daily"
    assert dag.schedule == "0 6 * * *"
    assert str(dag.timezone) == "Asia/Tashkent"
    assert dag.start_date == pendulum.datetime(2026, 12, 2, tz="Asia/Tashkent")
    assert dag.end_date == pendulum.datetime(2026, 12, 15, 6, tz="Asia/Tashkent")
    assert (dag.catchup, dag.max_active_runs, "urbancart" in dag.tags) == (True, 1, True)
    for task in dag.tasks:
        assert (task.owner, task.retries, task.retry_delay) == ("data-team", 2, dt.timedelta(minutes=5))


def test_dependencies(module):
    assert {task.task_id: set(task.downstream_task_ids) for task in module.dag.tasks} == {
        "wait_for_sales": {"load_sales"},
        "create_tables": {"load_sales"},
        "load_sales": {"check_quality"},
        "check_quality": {"build_daily_summary"},
        "build_daily_summary": {"write_report"},
        "write_report": set(),
    }


def test_sensor_frees_the_worker_slot(module):
    sensor = module.dag.get_task("wait_for_sales")
    assert (sensor.mode, sensor.poke_interval, sensor.timeout) == ("reschedule", 600, 3 * 60 * 60)


def test_business_date_uses_tashkent_time(module):
    run = pendulum.datetime(2026, 12, 6, 6, tz="Asia/Tashkent")
    assert module.business_date_for(run) == dt.date(2026, 12, 5)
    assert module.business_date_for(run.in_timezone("UTC")) == dt.date(2026, 12, 5)
    # 22:00 UTC on the 5th is already the 6th in Tashkent
    assert module.business_date_for(pendulum.datetime(2026, 12, 5, 22, tz="UTC")) == dt.date(2026, 12, 5)
