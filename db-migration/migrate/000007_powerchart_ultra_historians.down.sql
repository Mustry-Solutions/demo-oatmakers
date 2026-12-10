-- Puts the `public` history back in the layout of the releases before 1.0.12, when the
-- up migration kept it, and drops the two comparison schemas with their history.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables
               WHERE table_schema = 'public' AND table_name = 'tsdb_data_old') THEN
        DROP MATERIALIZED VIEW IF EXISTS public.tsdb_data_hourly CASCADE;
        DROP MATERIALIZED VIEW IF EXISTS public.tsdb_data_5min CASCADE;
        DROP TABLE IF EXISTS public.tsdb_data;
        ALTER TABLE public.tsdb_data_old RENAME TO tsdb_data;
        CREATE INDEX IF NOT EXISTS idx_tsdb_data_tag_time ON public.tsdb_data (tag_id, time DESC);
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.tables
               WHERE table_schema = 'public' AND table_name = 'tsdb_annotations_old') THEN
        DROP TABLE IF EXISTS public.tsdb_annotations;
        ALTER TABLE public.tsdb_annotations_old RENAME TO tsdb_annotations;
        ALTER INDEX IF EXISTS public.tsdb_annotations_old_pkey RENAME TO tsdb_annotations_pkey;
        ALTER INDEX IF EXISTS public.idx_tsdb_annotations_old_tag_time RENAME TO idx_tsdb_annotations_tag_time;
        ALTER INDEX IF EXISTS public.idx_tsdb_annotations_old_uuid RENAME TO idx_tsdb_annotations_uuid;
        ALTER SEQUENCE IF EXISTS public.tsdb_annotations_old_id_seq RENAME TO tsdb_annotations_id_seq;
    END IF;
END $$;

DROP SCHEMA IF EXISTS historian_sql CASCADE;
DROP SCHEMA IF EXISTS historian_ts CASCADE;
