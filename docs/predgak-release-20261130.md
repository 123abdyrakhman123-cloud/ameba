# PredGAK release 2026-11-30

Scope: 6th year -> GAK -> photo PredGAK -> five sections -> 31 subjects.
Import 586 questions, including the 27 explicitly approved records from the two
disputed-source files. Retain 11 review-only records outside the question bank.
Keep source answers and provenance. Repeated imports preserve question IDs.

## Production Baselines

- Bot: registry.fly.io/ameba-bot@sha256:1a8e2685db005503b109e0975871e23dc7f119f8185340377d8c0df573cd814b
- Web: registry.fly.io/ameba-web-prod@sha256:c2060d578d9a7f42e30272c49fd5d81fabca604251ab472262fbc848ff9d039a

The two Dockerfiles extend these immutable production images. The patch payload
verifies the baseline hash of each edited file before applying the navigation
delta. No development checkout is copied wholesale. Existing notification,
payment, administrator and authentication configuration remains unchanged.

## Data Safety

Before importing, the startup seeder checks the existing SQLite database and
creates an atomic backup beside it with suffix `.before-predgak-20261130`.
It never replaces the live database. Questions are appended transactionally;
existing questions, grants, accounts, sessions and answer history are retained.
New bank keys inherit the existing GAK access policy and price.
The importer creates an index on `questions(subject)` so startup rechecks do not
scan the entire production question bank for each source record.

Files under `question_data/predgak/november30` are immutable input snapshots.
Mixed-source hashes and reviewed routes are checked by the importer.

## Deployment

```sh
flyctl deploy -c fly.predgak-web.toml --ignorefile deploy/Dockerfile.predgak-web.dockerignore --remote-only --image-label predgak-20261130-r2
flyctl deploy -c fly.predgak-bot.toml --ignorefile deploy/Dockerfile.predgak-bot.dockerignore --remote-only --image-label predgak-20261130-r2
```

The website script URL changes to `app.js?v=predgak-20261130`.
Verify health checks, all five section names, 31 PredGAK bank keys, 586 questions,
11 unpublished provenance records, and an idempotent second import in each app.

## Verified Production Images

- Bot: registry.fly.io/ameba-bot@sha256:9c01bb4c96af779b7aca8e09d602aa6babe75cff3a46f097cb0f62995b3a9e20
- Web: registry.fly.io/ameba-web-prod@sha256:41908012fcf00a54a3bb2cb130fd6354dcf35edb051f579c262884a1dc25e183
- Both machines passed health checks on 2026-11-30 after the r2 rollout.
- Bot question count: 38,468 -> 39,054; web: 40,950 -> 41,536.
- Each database has 586 PredGAK questions, 597 source records and 11 review-only
  records. All 27 explicitly approved disputed questions are published.
- The live website serves the new navigation script and cache-busting version.
- The first bot rollout exposed slow full-table scans at startup; r2 adds the
  subject index. Query plans in both production databases confirm indexed lookup.

## Rollback

Redeploy the corresponding immutable baseline above using `flyctl deploy --image`.
Keep the current SQLite database: the additive PredGAK rows are ignored by the old
catalog. Do not restore a database backup over newer customer activity as a routine
code rollback.
