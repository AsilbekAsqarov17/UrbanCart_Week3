"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report

The work itself is in the `urbancart` package (include/, on PYTHONPATH). This file only says what
runs, when, and in which order. Nothing here reads files, variables or the database while the file
is being parsed: that happens inside the tasks, and so do the imports of the pipeline code.
"""
from __future__ import annotations

import datetime as dt
from contextlib import closing

import pendulum
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import DAG, Variable, task

TIMEZONE = "Asia/Tashkent"

# Airflow variable -> the value to use when it isn't set
DEFAULTS = {
    "urbancart_landing_dir": "/opt/airflow/data/landing",
    "urbancart_reports_dir": "/opt/airflow/reports",
    "urbancart_min_store_share": "0.8",
    "urbancart_max_reject_rate": "0.05",
}


# ---------------------------------------------------------------- helpers, only called inside tasks
def setting(name: str) -> str:
    return Variable.get(name, default=DEFAULTS[name])


def warehouse_connection():
    """The Airflow connection `urbancart_dw`. Use it in a `with` block, which closes it at the end."""
    from airflow.providers.postgres.hooks.postgres import PostgresHook

    return closing(PostgresHook(postgres_conn_id="urbancart_dw").get_conn())


def business_date_for(logical_date: dt.datetime) -> dt.date:
    """The 06:00 run of 6 December loads business day 5 December, which ended at 04:00 that morning.

    It comes from the run's logical date (UTC inside Airflow, so convert first) and never from the
    clock: re-running an old day must load that old day."""
    return logical_date.astimezone(pendulum.timezone(TIMEZONE)).date() - dt.timedelta(days=1)


# ---------------------------------------------------------------- tasks
# Airflow passes the run's `logical_date` to every function that has a parameter with this name.
def enough_files_arrived(logical_date) -> bool:
    from urbancart import files

    return files.sales_ready(
        setting("urbancart_landing_dir"),
        business_date_for(logical_date),
        float(setting("urbancart_min_store_share")),
    )


@task
def create_tables() -> None:
    from urbancart import warehouse

    with warehouse_connection() as conn:
        warehouse.create_tables(conn)


@task
def load_sales(logical_date=None) -> dict:
    from urbancart import files, transform, warehouse

    landing_dir = setting("urbancart_landing_dir")
    business_date = business_date_for(logical_date)
    expected = files.expected_stores(landing_dir, business_date)
    catalog = transform.load_catalog(landing_dir)
    batches = {
        store_id: transform.read_sales_file(path, business_date, catalog)
        for store_id, path in files.list_sales_files(landing_dir, business_date).items()
        if store_id in expected
    }
    with warehouse_connection() as conn:
        warehouse.load_sales(conn, business_date, batches)
    # Only a small summary: the return value is an XCom and lives in Airflow's metadata database.
    return {
        "business_date": business_date.isoformat(),
        "stores": len(batches),
        "rows_loaded": sum(len(batch.rows) for batch in batches.values()),
    }


@task
def check_quality(logical_date=None) -> None:
    from airflow.exceptions import AirflowFailException
    from urbancart import warehouse

    business_date = business_date_for(logical_date)
    max_reject_rate = float(setting("urbancart_max_reject_rate"))
    with warehouse_connection() as conn:
        problems = warehouse.check_quality(conn, business_date, max_reject_rate)
    if problems:
        # AirflowFailException = fail now, skip the retries: bad data is still bad in 5 minutes.
        raise AirflowFailException(f"Quality gate failed for {business_date}: {', '.join(problems)}")


@task
def build_daily_summary(logical_date=None) -> None:
    from urbancart import warehouse

    with warehouse_connection() as conn:
        warehouse.build_daily_summary(conn, business_date_for(logical_date))


@task
def write_report(logical_date=None) -> str:
    import json
    from pathlib import Path

    from urbancart import files, report

    landing_dir = setting("urbancart_landing_dir")
    business_date = business_date_for(logical_date)
    with warehouse_connection() as conn:
        content = report.build_report(
            conn,
            business_date,
            files.expected_stores(landing_dir, business_date),
            files.list_sales_files(landing_dir, business_date),
        )
    path = Path(setting("urbancart_reports_dir")) / f"{business_date.isoformat()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(path)


# ---------------------------------------------------------------- the DAG
with DAG(
    dag_id="urbancart_daily",
    description="Load yesterday's POS files, check them, publish the daily sales mart and report",
    schedule="0 6 * * *",                       # in the time zone of start_date: Tashkent
    start_date=pendulum.datetime(2026, 12, 2, tz=TIMEZONE),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz=TIMEZONE),
    catchup=True,
    max_active_runs=1,
    default_args={
        "owner": "data-team",
        "retries": 2,
        "retry_delay": dt.timedelta(minutes=5),
    },
    tags=["urbancart"],
    doc_md=__doc__,
) as dag:
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=enough_files_arrived,
        mode="reschedule",                      # give the worker slot back between two checks
        poke_interval=10 * 60,
        timeout=3 * 60 * 60,
    )

    (
        [wait_for_sales, create_tables()]
        >> load_sales()
        >> check_quality()
        >> build_daily_summary()
        >> write_report()
    )
