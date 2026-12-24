# Week 3 — Data Engineering with Apache Airflow · UrbanCart Retail

**GitHub repository:** https://github.com/AsilbekAsqarov17/UrbanCart_Week3

## About this solution

| File | What it does |
|---|---|
| `include/urbancart/files.py` | which files count for a day, which stores are expected, are we ready? (T1–T2) |
| `include/urbancart/parsing.py` | timestamps, numbers, the 04:00 business day (T3) |
| `include/urbancart/transform.py` | one POS file → valid rows, rejects, duplicates (T4) |
| `include/urbancart/warehouse.py` | load a day, build the mart, quality gate (T5–T7) |
| `include/urbancart/report.py` | the daily report (T7) |
| `dags/urbancart_daily.py` | the DAG: only what runs, when and in which order (T8–T10) |

**Decisions worth knowing**

- **Re-runs are safe** because each step replaces the whole day: `DELETE` the business date, then
  `INSERT`, in one transaction. A crash in the middle rolls back to the previous state.
- **The day comes from the run's logical date**, never from the clock, so clearing an old run loads
  that old day again.
- **Bad data fails without retries** (`AirflowFailException`). Technical errors, such as a lost
  database connection, are retried twice.
- **Works with psycopg2 and psycopg 3.** `PostgresHook` in Airflow 3.4 returns a psycopg 3 connection
  when psycopg 3 is installed, so the SQL uses only plain DB-API calls (`execute`, `executemany`).
- **If a published day is re-run and fails the gate**, its earlier mart rows and report stay as they
  were: the gate stops the new version from being published, it doesn't withdraw the old one.

**What the pilot data shows**

- **7 December fails the quality gate** (the run of 8 December): `HIGH_REJECTS:S08`. 177 of the 505
  lines from S08 are rejected (35%), and 173 of them are `BAD_PRICE`, because its POS exported a price
  of 0. Every other store is below 1.3% that day.
- **6 December** loads without S04 (its file is still `.part`) and **12 December** without S08 (its
  file is 0 bytes).
- **9 December** has a file from S13, which closed on the 8th. It is listed in `ignored_files`.
- **10 December** loads without S10 until its late file arrives; after the re-run S10 is included and
  no other day changes.

**Tests:** `PYTHONPATH=include pytest -q`. The database tests need `URBANCART_TEST_DSN` (see
`tests/test_examples.py`) and **wipe the `urbancart` schema** of that database. The DAG tests are
skipped where Airflow isn't installed.

---

**Deadline: Sunday 27 December 2026, 23:59 (Tashkent time).** Submit to the Telegram bot.

## The story

**UrbanCart** is a grocery chain with 13 stores in Tashkent, Samarkand, Bukhara and the Fergana
Valley. Every night each store's cash registers (the POS system) export the day's sales and upload
one CSV file to a shared folder.

Every morning at 07:00 the managers open the sales dashboard. Today a data analyst builds it by hand,
and it is often wrong:
- stores upload late, twice, or a corrected version;
- one store's POS sends times in UTC, another uses `;` and decimal commas;
- receipts after midnight end up in the wrong day;
- and when someone re-runs the script, the numbers double.

You are the data engineer. This week you build an **Airflow pipeline** that loads the sales of
every store into the warehouse each morning, checks the quality, publishes the daily figures, and
can be re-run safely at any time.

## What you'll practise

| Topic | Where |
|---|---|
| Running Airflow locally with Docker | setup |
| DAGs, tasks, operators, dependencies | T8, T9 |
| Scheduling: cron, time zones, `start_date`, `catchup`, logical dates, backfills | T8, T10 |
| Sensors that wait without blocking a worker | T2, T9 |
| Retries: when to retry and when to fail fast | T9 |
| Connections and variables (no passwords in code) | T9 |
| Idempotent loads: a retry or a re-run never duplicates data | T5, T6, T10 |
| Late-arriving data, data quality gates | T7, T10 |
| Python for real files: formats, time zones, validation | T1–T4 |

## What's in this folder

```
README.md            this file: setup, how to run, how to submit
DATASET.md           the data and the BUSINESS RULES (the grader follows them exactly)
TASKS.md             the 10 tasks and their points
dags/                YOUR DAG: urbancart_daily.py
include/urbancart/   YOUR pipeline code (plain Python, testable without Airflow)
data/landing/        the landing zone: stores, products, 14 days of POS files (1–14 December)
data/landing_late/   files that arrive late (you'll use them for T10)
tests/               public examples; add your own
docker/              database init script
docker-compose.yml   Airflow 3.4 + PostgreSQL
requirements-dev.txt pytest and psycopg2 for running the tests on your laptop
```

## Setup (30 minutes)

You need **Docker Desktop** with at least 4 GB of memory (Settings → Resources) and Python 3.11+.

```bash
cd UrbanCart_Week3
docker compose up -d                 # the first start downloads the Airflow image (3.5 GB on disk)
docker compose ps                    # wait until airflow is "healthy" (1-2 minutes)
```

Open **http://localhost:8080**. Locally there is no login.

On **Linux** only, run this once before `docker compose up`, so the files Airflow writes belong to
you: `echo "AIRFLOW_UID=$(id -u)" > .env`

The warehouse is the PostgreSQL database `urbancart`. Look at it from DBeaver: host `localhost`,
port `5434`, database/user/password `urbancart`. Inside Docker, Airflow reaches it through the
connection **`urbancart_dw`**, which `docker-compose.yml` defines (`AIRFLOW_CONN_URBANCART_DW`). You
can see it in the UI under Admin → Connections.

### Part A: test your Python code without Airflow

```bash
python -m venv .venv && source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
PYTHONPATH=include pytest -q                            # Windows: set PYTHONPATH=include
```

### Part B: run your DAG

Run one day from the command line. This is the fastest way to debug: logs go straight to your
terminal, and nothing is scheduled:

```bash
docker compose exec airflow airflow dags test urbancart_daily 2026-12-06T06:00:00+05:00
```

The run of **6 December 06:00** loads business day **5 December** (TASKS.md explains why).

Then let Airflow do it for real:
1. In the UI, open `urbancart_daily` and **unpause** it. Because of `catchup=True`, Airflow creates
   a run for every day from 2 to 15 December and runs them one by one (`max_active_runs=1`).
2. Watch the Grid view. One day should **fail** at `check_quality`: find out why in the task log,
   and check that its mart rows and report were not written.
3. Look at `reports/` and at the tables in DBeaver.

Re-running a day is how real pipelines are repaired: click the run, then **Clear**. From the command
line (here: the run of 11 December, which loads business day 10 December):

```bash
docker compose exec airflow airflow tasks clear urbancart_daily --start-date 2026-12-11 --end-date 2026-12-11T23:00:00 --yes
```

To re-run a whole period: `airflow backfill create --dag-id urbancart_daily --from-date ... --to-date ...
--reprocess-behavior completed` (in Airflow 3, `airflow dags backfill` no longer exists).

### The late file (T10)

One store's file for one day is not in `data/landing/`. That day loads without it, and the report
lists the store as missing. The file is in `data/landing_late/`:

1. copy it to the same place under `data/landing/`;
2. **Clear** that day's run (the run of the NEXT morning) in the UI;
3. check that the store now appears in the report and the mart, and that nothing was duplicated.

That is exactly what the grader does.

### Useful commands

```bash
docker compose logs -f airflow                       # scheduler / DAG processor logs
docker compose exec airflow airflow dags list-import-errors
docker compose exec airflow airflow variables set urbancart_min_store_share 0.9
docker compose exec airflow bash                     # a shell inside the container
docker compose down                                  # stop (your data stays)
docker compose down -v                               # stop and DELETE the databases (start over)
```

A new or changed DAG file appears in the UI within ~30 seconds. If it doesn't, run
`list-import-errors`.

## Suggested plan

| Day | Work |
|---|---|
| Mon | setup, Airflow UI tour; read DATASET.md; T1–T3 |
| Tue | T4 (the biggest Python task) |
| Wed | T5–T7: the warehouse functions, tested with pytest |
| Thu | T8–T9: the DAG; run single days with `airflow dags test` |
| Fri | unpause, catch up, investigate the failed day · Q&A session: bring your questions |
| Sat–Sun | T10: the late file and re-runs; your own tests; README; submit |

## How you are graded

Your code is graded **automatically**, out of 100 points (the points of each task are in TASKS.md).
- The hidden tests run your functions **and your DAG** on a **different dataset** with the same rules:
  other days, stores and problems. Write to the rules in DATASET.md, not to the data.
- The Python tasks are tested with correct inputs, so a bug in one task doesn't cost you the others.
- The DAG is run with `dag.test()`, with the grader's own connection `urbancart_dw` and variables.
  A hard-coded path, host or password breaks it.
- A function that raises `NotImplementedError` scores 0 for that task. Submit what you have:
  partial work earns partial points.

## How to submit

1. **ZIP your project folder** (the one with `dags/` and `include/`) and send it to the Telegram bot
   as a **file**. The bot only takes `dags/*.py` and `include/**/*.py`, so you don't need to remove
   `data/` or `logs/`. You have **2 attempts**; the better one counts.
2. Push the same code to a **public GitHub repository** with at least 5 meaningful commits, and put
   the link at the top of your `README.md`.

## Rules

- **Don't rename** files, functions or arguments. The grader imports them.
- Libraries: the Python standard library plus what the Airflow image already contains (Airflow,
  the Postgres provider, psycopg2, pendulum, pandas). You don't need pandas this week.
- AI tools are allowed for learning and help. You must be able to explain every line in the defense.
- Questions: ask in the discussion group. Answers are shared with everyone.
