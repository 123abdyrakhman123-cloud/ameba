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
flyctl deploy -c fly.predgak-web.toml --ignorefile deploy/Dockerfile.predgak-web.dockerignore --remote-only --image-label predgak-20261130
flyctl deploy -c fly.predgak-bot.toml --ignorefile deploy/Dockerfile.predgak-bot.dockerignore --remote-only --image-label predgak-20261130
```

The website script URL changes to `app.js?v=predgak-20261130`.
Verify health checks, all five section names, 31 PredGAK bank keys, 586 questions,
11 unpublished provenance records, and an idempotent second import in each app.

## Rollback

Redeploy the corresponding immutable baseline above using `flyctl deploy --image`.
Keep the current SQLite database: the additive PredGAK rows are ignored by the old
catalog. Do not restore a database backup over newer customer activity as a routine
code rollback.
