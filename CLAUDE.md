# CLAUDE.md

Gym DSS: a decision support system that ranks gyms with TOPSIS.
Stack: Python 3.12+, Django 5/6, Django Ninja, Pydantic v2, PostgreSQL 16 (SQLite fallback).
UI text, error messages and code comments are in Vietnamese. Keep them in Vietnamese.

## Commands

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # 5 criteria + 4 sample gyms; safe to re-run
python manage.py seed_real          # 10 real Cầu Giấy gyms (distance, equipment estimated); safe to re-run
python manage.py runserver          # UI at /, API docs at /api/docs, admin at /admin
python manage.py test               # 48 tests; must stay green
python manage.py makemigrations --check --dry-run   # run after any model change
docker compose up --build           # app + Postgres 16
```

Database choice: if `POSTGRES_HOST` is set, Postgres is used (`POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, `POSTGRES_PORT`); otherwise SQLite at `db.sqlite3`. Run the test suite on
Postgres before calling a DB-related change done: constraints behave differently on SQLite.

## Layout and layer rules

```
dss/engine/topsis.py   pure TOPSIS. No Django imports, no DB, no HTTP.
dss/engine/electre.py  pure ELECTRE (cross-check only), same inputs as topsis().
dss/services.py        the only code that reads/writes the DB for ranking
dss/api.py             Ninja endpoints: validate, call service, shape response. No math here.
dss/schemas.py         Pydantic v2 request/response schemas
dss/models.py          gym, criterion, gym_score, decision_run, decision_result (db_table set explicitly)
dss/templates/dss/index.html   single-page UI, plain HTML + JS, talks only to /api
dss/management/commands/seed_demo.py
dss/tests/test_engine.py   engine tests, no DB (SimpleTestCase)
dss/tests/test_api.py      API tests through the Django test client
```

Keep these boundaries:
- New math goes in `dss/engine/` as a pure function, tested with `SimpleTestCase`.
- A new ranking method (e.g. ELECTRE) gets its own file in `dss/engine/` with the same inputs as
  `topsis(values, weights, benefit)`, and is selected through `DecisionRun.method`.
- Endpoints never compute scores and never build the matrix themselves.

## ELECTRE cross-check (done)

- `test_engine.ElectreMatchesCourseExample` reproduces the budget-cut example (C = 0.5, D = 0.5,
  kernel {A1}). Like the TOPSIS test, it is ground truth; do not edit its expected numbers.
- Follows the PDF: cost columns become 1/x before normalization; D_kl is the *sum* form
  (D_kl + D_lk = 1), not the max form. The PDF computed D from its rounded step-2 table, so D is
  checked to 4 decimals from that table and to 2.5e-4 at full precision.
- Not stored: `services.electre_check(run)` recomputes it from `input_snapshot` and returns
  `electre: {c_threshold, d_threshold, kernel, note}` on every decision response. `DecisionRun.method`
  stays `topsis`. Mutually outranking gyms are merged (SCC) before taking the kernel.

## Invariants (do not break)

- `test_engine.TopsisMatchesCourseExample` reproduces the course PDF's scholarship example
  (students A-F) to 4 decimals. It is the ground truth. Never edit its expected numbers to make a change pass.
- Each criterion has `direction`: `benefit` (higher is better) or `cost` (lower is better, e.g. price,
  distance). For cost columns A* takes the min and A- takes the max.
- `gym_score.value > 0` (DB check constraint + schema). A zero column divides by zero in step 1.
- `decision_run.input_snapshot` stores the raw matrix at run time. Rebuild steps from the snapshot,
  never from current `gym_score` rows, so editing a price does not change old results.
- `decision_result.gym` is `SET_NULL` and `gym_name` is copied: deleting a gym keeps history.
- Ranking: equal C* (rounded to 1e-9) share a rank; within a tie, smaller S* is listed first.
- Reading the matrix is one query regardless of gym count (`select_related`). There is a test
  comparing query counts for 2 vs 4 gyms; keep it passing (no N+1).
- Weights must be > 0 and sum to 1 (tolerance 1e-6); at least 2 distinct gyms per decision.

## API conventions

- Errors: 404 unknown gym, 409 duplicate gym name, 422 invalid input. Service code raises
  `DecisionError(detail, status)`; the handler in `api.py` turns it into `{"detail": "..."}`.
- JSON is rendered with `ensure_ascii=False` (`UTF8Renderer`), so Vietnamese is returned as is.
- Response floats for S*, S-, C* are rounded to 4 decimals in `_decision_out`; the engine keeps full precision.

## Workflow

- Explain changes with a small worked example: realistic mock data (2-4 gyms), shown as
  request JSON -> schema object -> SQL emitted -> engine output -> response JSON.
- For ORM changes, show the SQL actually emitted (`CaptureQueriesContext` or `str(qs.query)`).
- Add or update tests in the same change. Run `python manage.py test` before finishing.
- Model change -> new migration in `dss/migrations/`; never edit `0001_initial.py`.
- Commit messages: short imperative subject, then a body explaining why.

## Known future work

- Per-user distance from coordinates instead of a fixed `distance` score.
- Hard filters (e.g. max price) applied before step 1, so filtered gyms do not affect normalization.
- Weight sensitivity analysis (vary each weight by +/-0.05, report if rank 1 changes).
