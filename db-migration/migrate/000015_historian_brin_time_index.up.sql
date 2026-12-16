-- The TimescaleDB Historian tables (historian_ts.tsdb_data for `Timescale`, public.tsdb_data for
-- `OatmakersHistory`) get a BRIN index on t_stamp in place of the B-tree TimescaleDB creates by
-- default (timescaledb-historian-module#438).
--
-- With a B-tree on t_stamp alone, PostgreSQL can plan a per-tag lookup (the first and last row of
-- an entry, the value just before or after a chart window) as a walk of that index in time order
-- that filters on tagid. When the entry has no row nearby, the walk reads every other entry's
-- rows. On this database the module's hourly tag statistics hit their 120 s timeout every run
-- that way, on TimescaleDB 2.30 and 2.31 alike, and a chart's bounding values took 2 to 22 s
-- before the providers were set to plan every statement with its values. A BRIN index can still
-- find a time range, for the rollup refresh, but cannot return rows in time order, so per-tag
-- lookups go by the (tagid, t_stamp) index. It is also tiny (24 kB instead of 43 MB per 3 M rows).
--
-- Any B-tree whose first column is t_stamp goes (public's is tsdb_data_new_t_stamp_idx since
-- 000007). The build holds up the historians' writes for a second or two; they buffer meanwhile.
-- On a fresh database the module has not created historian_ts.tsdb_data yet: it does nothing there,
-- and the module's B-tree stays until a module release makes the change itself.
DO $$
DECLARE
    t text;
    idx text;
BEGIN
    FOREACH t IN ARRAY ARRAY['historian_ts.tsdb_data', 'public.tsdb_data'] LOOP
        IF to_regclass(t) IS NULL THEN
            RAISE NOTICE '% does not exist yet: nothing to change.', t;
            CONTINUE;
        END IF;
        EXECUTE format('CREATE INDEX IF NOT EXISTS tsdb_data_t_stamp_brin ON %s USING brin (t_stamp) '
                       'WITH (autosummarize = on)', t);
        FOR idx IN
            SELECT format('%I.%I', n.nspname, ic.relname)
              FROM pg_index i
              JOIN pg_class ic ON ic.oid = i.indexrelid
              JOIN pg_namespace n ON n.oid = ic.relnamespace
              JOIN pg_am am ON am.oid = ic.relam
              JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[0]
             WHERE i.indrelid = to_regclass(t) AND am.amname = 'btree' AND a.attname = 't_stamp'
        LOOP
            EXECUTE 'DROP INDEX ' || idx;
            RAISE NOTICE 'Dropped %.', idx;
        END LOOP;
    END LOOP;
END $$;
