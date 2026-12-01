# CLAUDE.md

Gym DSS: a decision support system that screens, ranks and compares gyms, following the course
"Hệ trợ giúp quyết định" (TD Khang, HUST), chapters 1-3.
Stack: Python 3.12+, Django 5/6, Django Ninja, Pydantic v2, PostgreSQL 16 (SQLite fallback).
UI text, error messages and code comments are in Vietnamese. Keep them in Vietnamese.

## Commands

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # 9 criteria, packages/PT + 4 sample gyms; safe to re-run
python manage.py seed_real          # 10 Cầu Giấy gyms (7 static scores; temperature/cleanliness illustrative)
python manage.py runserver          # UI at /, API docs at /api/docs, admin at /admin
python manage.py test               # 124 tests; must stay green
python manage.py makemigrations --check --dry-run   # run after any model change
docker compose up --build           # app + Postgres 16
```

Database choice: if `POSTGRES_HOST` is set, Postgres is used (`POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, `POSTGRES_PORT`); otherwise SQLite at `db.sqlite3`. Run the test suite on
Postgres before calling a DB-related change done: constraints and `jsonb` key order differ from SQLite.

## Layout and layer rules

```
dss/engine/            pure functions. No Django imports, no DB, no HTTP.
  matrix.py            Matrix(names, codes, directions, targets, values); BENEFIT / COST / TARGET
  prepare.py           cost -> 1/x, target -> exp(-z^2/2), linear and vector normalization
  screening.py         dominance, conjunctive, disjunctive, sequential elimination
  topsis.py            TOPSIS; check_matrix() shared input check
  electre.py           ELECTRE engine (C/D indices, outranking, SCC-merged kernel); used by both
                       the ELECTRE method and the TOPSIS cross-check
  methods.py           SAW, Maximax, Maximin, ELECTRE (wraps electre.py), PROMETHEE; METHODS registry
  weights.py           rank-sum, pairwise table, AHP (+ CR)
  pipeline.py          evaluate() = screening -> method -> ranking; stability() for sensitivity
dss/services.py        the only code that reads/writes the DB for decisions
dss/api.py             Ninja endpoints: validate, call service, shape response. No math here.
dss/schemas.py         Pydantic v2 request/response schemas
dss/models.py          gym, criterion, gym_score, decision_run, decision_result (db_table set explicitly)
dss/templates/dss/index.html   single-page UI, plain HTML + JS, talks only to /api
dss/tests/test_course_ch3.py   engine vs. the chapter 3 slide examples
dss/tests/test_engine.py       TOPSIS (scholarship) and ELECTRE (budget-cut) vs. the course examples
dss/tests/test_api.py, test_api_v2.py   API tests through the Django test client
```

Keep these boundaries:
- New math goes in `dss/engine/` as a pure function, tested with `SimpleTestCase` against a worked
  example (from the slides when one exists, otherwise numbers computed by hand and shown in the test).
- A new ranking method is a function `(Matrix, weights_list, params) -> MethodOutput` registered in
  `METHODS`; add its code to `MethodName` in `schemas.py`. Nothing else should need to change.
- Endpoints never compute scores and never build the matrix themselves.

## Invariants (do not break)

- The slide-example tests are ground truth: `TopsisMatchesCourseExample`, `Electre` (Cpq, Dpq,
  kernel {A1}), `Weights` (AHP 0.48/0.10/0.36/0.06), `Normalization`, `Screening`. Never edit their
  expected numbers to make a change pass. Slides truncate digits, hence the 5e-4 tolerance.
- Criterion `direction`: `benefit`, `cost`, or `target` (needs `target_value`, DB constraint).
  Linguistic criteria have `scale` (labels worst -> best); scores are positions 1..k.
- TOPSIS handles cost columns by taking the min as A*. Every other method uses the slide's
  transformation (cost -> 1/x, then treat as benefit). Do not unify these: it would change TOPSIS results.
- Screening order: thresholds first, dominance second (see the docstring in `screening.py`).
- `gym_score.value > 0` (DB check constraint + schema). A zero column divides by zero.
- `decision_run.input_snapshot` stores the raw matrix of all candidates at run time, with directions
  and targets. Rebuild steps and sensitivity from the snapshot, never from current rows.
  Old snapshots (before migration 0002) only have `benefit`; `_matrix_from_snapshot` handles both.
- `decision_result.gym` is `SET_NULL` and `gym_name` is copied: deleting a gym keeps history.
- Ranking: equal scores (rounded to 1e-9) share a rank; `tiebreak` only orders display within a tie.
  ELECTRE: kernel = rank 1, everything else rank 2.
- Reading the matrix is one query regardless of gym count (`select_related`); a test compares
  query counts for 2 vs 4 gyms (no N+1).
- Weights must be > 0 and sum to 1 (tolerance 1e-6); at least 2 distinct gyms per decision.
- ELECTRE thresholds: `electre()` defaults to the slide rule (C, D = mean of the indices; outranks when
  C_kl >= C and D_kl < D). The TOPSIS cross-check (`services.electre_check`) deliberately passes fixed
  C = D = 0.5 (budget-cut example): with tied gyms the mean C rises above 0.5 (2 identical gyms + 1 other
  give 0.667) and the "top two are close" note would disappear. Keep the two separate.
- Iterate criteria in `mx.codes` order, never in the order of a JSON dict read back from Postgres.

## ELECTRE cross-check

- Every TOPSIS decision response has `electre: {c_threshold, d_threshold, kernel, note}`, recomputed
  from `input_snapshot` on the gyms left after screening; `null` for other methods or a single survivor.
- `note` is set when TOPSIS rank 1 and rank 2 are both in the ELECTRE kernel.

## API conventions

- Errors: 404 unknown gym, 409 duplicate gym name, 422 invalid input. Service code raises
  `DecisionError(detail, status)`; engine `ValueError`s are converted to it.
- JSON is rendered with `ensure_ascii=False` (`UTF8Renderer`), so Vietnamese is returned as is.
- Response floats are rounded to 4 decimals in `_decision_out`; the engine keeps full precision.
- `closeness` in responses is kept for old clients and equals `score` only for TOPSIS.
- The browser requests geolocation only after a user click. User coordinates are request-only; snapshots
  retain the calculated distance matrix, not the raw location. Missing location or permission falls back
  to the seeded `distance` score; location-based runs require coordinates for each participating gym.
- Gym coordinates are optional but must be a complete, in-range latitude/longitude pair. Seed coordinates
  are illustrative and must be verified before real decisions.

## Workflow

- Explain changes with a small worked example: realistic mock data (2-4 gyms), shown as
  request JSON -> schema object -> SQL emitted -> engine output -> response JSON.
- For ORM changes, show the SQL actually emitted (`CaptureQueriesContext` or `str(qs.query)`).
- Never put numbers in docs or examples that were not produced by running the code.
- Add or update tests in the same change. Run `python manage.py test` on both databases before finishing.
- Model change -> new migration in `dss/migrations/`; never edit an applied migration. Prefer
  `RenameField` over remove + add so old results survive.
- Commit messages: short imperative subject, then a body explaining why.

## Known future work

- OWA operators with an ORness slider (chapter 3, section C).
- Combining objective and subjective information (matrices P, Q; chapter 3).
- A form in the UI to fill in missing scores for existing gyms (today only via `PUT /api/gyms/{id}/scores`).
