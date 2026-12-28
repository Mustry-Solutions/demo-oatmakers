# db-migration/migrate/

golang-migrate pairs for the database the gateway's connections use
(`ignition`). They run BEFORE anything ships: locally with
`scripts/migrate.sh up` (setup.sh does it for you), on your Part 0 test
gateway's own database by your test workflow, and on production by the
Deploy workflow. A failed migration stops the deploy.

Rules (lab 06):

- **Always pairs.** `NNNNNN_name.up.sql` creates, `NNNNNN_name.down.sql`
  undoes it. CI fails the PR if one of the two is missing.
- Numbers are the ledger order: take the next free number, exactly like the
  release tags.
- The applied position lives in each database's `schema_migrations` table,
  the same table in every environment. Your local database, your test
  gateway's database and production's each keep their own position.

`000001` to `000006` build the demo's simulation schema `oat_demo`.
`000007` creates the schemas of the two historians PowerChart Ultra compares
(`historian_ts`, `historian_sql`) and moves older TimescaleDB history in `public`
to the layout of the TimescaleDB Historian 1.0.x. `000013` gives an
existing `historian_ts.tsdb_data` one-day chunks, so that with the provider's
`compressAfterDays: 1` a day's history is compressed two to three days after it began
(the compression policy runs once a day). On a fresh database it runs before the module
has created the table, does nothing, and the module's seven-day chunks stay. `000014`
drops the pre-1.0.x tables 000007 kept (`public.tsdb_data_old`,
`public.tsdb_annotations_old`) when nothing else depends on them.
`000015` gives both historian tables (`historian_ts.tsdb_data`, `public.tsdb_data`) a BRIN
index on `t_stamp` in place of the B-tree TimescaleDB creates, so a per-tag lookup can no
longer walk every entry's rows in time order (timescaledb-historian-module#438). On a fresh
database it changes only `public.tsdb_data`: the module creates `historian_ts.tsdb_data`
later, with its B-tree.
`000016` adds an hourly TimescaleDB job, `oat_demo.compress_closed_historian_chunks`, that
compresses each chunk of `historian_ts.tsdb_data` an hour after it closes. The module's own
policy waits until a chunk ended more than `compressAfterDays` (at least one day) ago and
runs once a day, and an uncompressed day that is no longer cached takes PowerChart Ultra
about 18 s to read on production, against about 20 ms compressed. The module resets its
policy on every Gateway start, so the job sits next to it rather than changing it.
`000017` shortens the saved chart of the daily average output on the SQL Historian page from
30 to 7 days: the SQL Historian loads every value of the range into the gateway's memory.
The charts are written once, at the first setup, so an existing database needs this change.
