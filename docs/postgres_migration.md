# Migrating from SQLite to PostgreSQL

The app already reads its database configuration from `DATABASE_URL` (via
`dj-database-url`) and falls back to local SQLite when that variable is
unset — see `college_management_system/settings.py`. Switching to Postgres
is a configuration change, not a code change, but the steps below cover the
one migration file that needed a real fix, plus how to move existing data
over.

## 1. Environment variables

Set these in `.env` (local) or your host's environment config (production):

```
DATABASE_URL=postgres://USER:PASSWORD@HOST:5432/DBNAME
DATABASE_SSL_REQUIRE=True   # production / managed Postgres (Render, Heroku, RDS, ...)
```

Leave `DATABASE_URL` unset to keep using local SQLite — nothing else changes.

`DATABASE_SSL_REQUIRE` should be `False` for a local Postgres instance (no
SSL configured) and `True` for any managed Postgres provider, which
typically require SSL and reject plain connections.

## 2. Dependencies

`psycopg2-binary` is already in `requirements.txt`. Install it (and anything
else new) with:

```
pip install -r requirements.txt
```

## 3. Apply migrations

```
python manage.py migrate
```

This creates the schema on the fresh Postgres database. One pre-existing
migration (`main_app/migrations/0002_create_room_and_timetable.py`) used to
run hand-written SQLite DDL (`... AUTOINCREMENT ...`) unconditionally. That
table creation was already fully redundant — `0001_initial.py`'s
`CreateModel` operations create both tables portably — so the raw SQL was a
silent no-op on SQLite but a hard syntax error on Postgres. It's now scoped
to only run when `schema_editor.connection.vendor == "sqlite"`, which
preserves the exact original (no-op) behavior there and is a clean no-op
everywhere else.

## 4. Moving existing data over

If you have existing data in `db.sqlite3` you want to carry over (rather
than starting Postgres empty), use Django's `dumpdata`/`loaddata`:

```
# 1. Dump from SQLite (DATABASE_URL unset, or pointed at sqlite)
python manage.py dumpdata \
  --natural-foreign --natural-primary \
  -e contenttypes -e auth.permission -e admin.logentry -e sessions -e axes \
  --indent 2 -o datadump.json

# 2. Point DATABASE_URL at Postgres, create the schema
export DATABASE_URL=postgres://USER:PASSWORD@HOST:5432/DBNAME
python manage.py migrate

# 3. Load the data in
python manage.py loaddata datadump.json
```

`contenttypes`, `auth.permission`, `admin.logentry`, `sessions`, and `axes`
(login-attempt tracking) are excluded because they're either regenerated
automatically by Django/migrations or are point-in-time operational data
that shouldn't be carried over — including them risks primary-key collisions
with what the target database's own migrations already created.
`--natural-foreign --natural-primary` makes the dump reference related
objects by their natural keys instead of raw numeric IDs, which avoids
foreign-key mismatches if the two databases assigned different primary keys
to the same logical rows.

This was tested end-to-end against a real local Postgres instance: dumped
268 records from the project's SQLite database, loaded them into Postgres,
and confirmed matching row counts across `CustomUser`, `Course`, `Subject`,
`Student`, and `Staff`.

**Uploaded files are not included.** `dumpdata`/`loaddata` only moves
database rows — the `media/` directory (profile pictures, leave
attachments, notes, fee receipts) needs to be copied separately, or moved to
object storage (see the planned Cloud Media Storage step).

## 5. Deployment considerations

- **Connection reuse**: `conn_max_age=500` is already set, so Django reuses
  a persistent connection for 500 seconds instead of reconnecting on every
  request — meaningfully cheaper than SQLite's per-process file handle model
  once there's real concurrent traffic.
- **SSL**: turn on `DATABASE_SSL_REQUIRE=True` for any managed Postgres
  provider.
- **Backups**: unlike SQLite (a single file you could just copy), Postgres
  needs a real backup strategy (`pg_dump` on a schedule, or your host's
  managed backup feature) — this isn't automated by anything in this repo.
- **MongoDB note**: this project also has an optional, separate Djongo/MongoDB
  path (`MONGODB_URI`), which takes precedence over `DATABASE_URL` if both
  are set. That path is unrelated to this migration and untouched by it.
