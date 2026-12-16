-- Back to the B-trees on t_stamp the tables had before 000015, under their old names.
DO $$
BEGIN
    IF to_regclass('historian_ts.tsdb_data') IS NOT NULL THEN
        CREATE INDEX IF NOT EXISTS tsdb_data_t_stamp_idx ON historian_ts.tsdb_data (t_stamp DESC);
        DROP INDEX IF EXISTS historian_ts.tsdb_data_t_stamp_brin;
    END IF;
    IF to_regclass('public.tsdb_data') IS NOT NULL THEN
        CREATE INDEX IF NOT EXISTS tsdb_data_new_t_stamp_idx ON public.tsdb_data (t_stamp DESC);
        DROP INDEX IF EXISTS public.tsdb_data_t_stamp_brin;
    END IF;
END $$;
