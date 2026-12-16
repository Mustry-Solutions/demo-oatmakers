-- Migration 000007 moved the `OatmakersHistory` history in public to the layout of the
-- TimescaleDB Historian 1.0.x and kept the old tables as tsdb_data_old and
-- tsdb_annotations_old. Nothing has read them since: the provider uses public.tsdb_data.
--
-- Each is dropped only when nothing but its own chunks, indexes and sequences depends on it
-- (no view, no foreign key into it). Otherwise it stays, with a notice: a failing migration
-- would leave production's schema_migrations dirty and stop every later deploy.
DO $$
DECLARE
    t text;
    dependents text;
BEGIN
    FOREACH t IN ARRAY ARRAY['public.tsdb_data_old', 'public.tsdb_annotations_old'] LOOP
        CONTINUE WHEN to_regclass(t) IS NULL;
        SELECT string_agg(DISTINCT pg_describe_object(d.classid, d.objid, d.objsubid), ', ')
          INTO dependents
          FROM pg_depend d
         WHERE d.refclassid = 'pg_class'::regclass
           AND d.refobjid = to_regclass(t)
           AND d.deptype = 'n'
           -- its chunks: child tables of the hypertable
           AND NOT (d.classid = 'pg_class'::regclass
                    AND d.objid IN (SELECT inhrelid FROM pg_inherits WHERE inhparent = to_regclass(t)));
        IF dependents IS NOT NULL THEN
            RAISE NOTICE '% is kept: % depend(s) on it.', t, dependents;
        ELSE
            EXECUTE format('DROP TABLE %s', t);
            RAISE NOTICE 'Dropped %.', t;
        END IF;
    END LOOP;
END $$;
