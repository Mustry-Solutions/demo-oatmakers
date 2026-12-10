-- PowerChart Ultra compares the same line signals in two historians:
--   historian_ts   the TimescaleDB Historian provider `Timescale`
--   historian_sql  Ignition's SQL Historian provider `SQL` (connection OatmakersHistorianSQL)
-- Both create their own tables on start; they only need their schema.
CREATE SCHEMA IF NOT EXISTS historian_ts;
CREATE SCHEMA IF NOT EXISTS historian_sql;

-- The TimescaleDB Historian 1.0.x (module id com.mustrysolutions.timescaledb) stores
-- tsdb_data in the SQL Tag Historian column layout. The `OatmakersHistory` provider's
-- tables in `public` may still have the layout of the releases before 1.0.12: move them
-- over with the module's own migrate-tsdb-data-to-sqlh-columns.sql, limited to `public`.
-- The old tables stay as tsdb_data_old and tsdb_annotations_old. The module recreates the
-- rollups, compression and integer-now function when it starts.
--
-- The gateway keeps writing history while this runs, so each old table is locked before it
-- is read. golang-migrate runs this file as one statement batch, in one transaction, so the
-- locks hold until the renames commit. Without them, a row written after the copy started
-- would stay behind in tsdb_data_old and fail the row count check, and an annotation written
-- after the empty check would be dropped. Writes wait until the migration commits.
DO $$
DECLARE
    old_count bigint;
    new_count bigint;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.tables
                   WHERE table_schema = 'public' AND table_name = 'tsdb_data') THEN
        RAISE NOTICE 'public.tsdb_data does not exist: the module creates it.';
    ELSIF EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'public' AND table_name = 'tsdb_data' AND column_name = 't_stamp') THEN
        RAISE NOTICE 'public.tsdb_data already has the 1.0.x layout.';
    ELSE
        LOCK TABLE public.tsdb_data IN ACCESS EXCLUSIVE MODE;
        DROP MATERIALIZED VIEW IF EXISTS public.tsdb_data_hourly CASCADE;
        DROP MATERIALIZED VIEW IF EXISTS public.tsdb_data_5min CASCADE;

        CREATE TABLE public.tsdb_data_new (
            tagid         INTEGER          NOT NULL,
            intvalue      BIGINT,
            floatvalue    DOUBLE PRECISION,
            stringvalue   VARCHAR(255),
            datevalue     TIMESTAMP,
            dataintegrity INTEGER          NOT NULL DEFAULT 192,
            t_stamp       BIGINT           NOT NULL
        );
        PERFORM create_hypertable('public.tsdb_data_new', 't_stamp',
                                  chunk_time_interval => 604800000::bigint);

        -- Each value goes to the column of its tag's data type
        -- (0 Integer, 1 Float, 2 String, 3 DateTime, 4 Boolean; unknown is Float).
        INSERT INTO public.tsdb_data_new
            (tagid, intvalue, floatvalue, stringvalue, datevalue, dataintegrity, t_stamp)
        SELECT
            d.tag_id,
            CASE COALESCE(te.data_type, 1)
                WHEN 0 THEN d.value_double::bigint
                WHEN 4 THEN CASE
                                WHEN lower(d.value_string) IN ('true', '1', 't') THEN 1
                                WHEN lower(d.value_string) IN ('false', '0', 'f') THEN 0
                            END
            END,
            CASE WHEN COALESCE(te.data_type, 1) IN (0, 2, 3, 4) THEN NULL ELSE d.value_double END,
            CASE WHEN COALESCE(te.data_type, 1) = 2 THEN left(d.value_string, 255) END,
            CASE WHEN COALESCE(te.data_type, 1) = 3 AND d.value_string ~ '^\d{4}-\d{2}-\d{2}'
                 THEN d.value_string::timestamp END,
            d.quality,
            d.time
        FROM public.tsdb_data d
        LEFT JOIN public.tsdb_te te ON te.id = d.tag_id;

        SELECT count(*) INTO old_count FROM public.tsdb_data;
        SELECT count(*) INTO new_count FROM public.tsdb_data_new;
        IF old_count <> new_count THEN
            RAISE EXCEPTION 'tsdb_data row count mismatch (old %, new %)', old_count, new_count;
        END IF;

        ALTER TABLE public.tsdb_data RENAME TO tsdb_data_old;
        ALTER TABLE public.tsdb_data_new RENAME TO tsdb_data;
        -- The old table holds the index name the module creates IF NOT EXISTS.
        DROP INDEX IF EXISTS public.idx_tsdb_data_tag_time;
        CREATE INDEX idx_tsdb_data_tag_time ON public.tsdb_data (tagid, t_stamp DESC);
        RAISE NOTICE 'Moved % rows of public.tsdb_data to the 1.0.x layout.', new_count;
    END IF;

    -- Annotations: the 1.0.x table has other columns (tagid, epoch-ms times). An empty old
    -- table is dropped; one with rows is kept as tsdb_annotations_old, with its index and
    -- sequence names freed for the table the module creates.
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = 'tsdb_annotations'
                 AND column_name = 'annotation_id') THEN
        LOCK TABLE public.tsdb_annotations IN ACCESS EXCLUSIVE MODE;
        IF NOT EXISTS (SELECT 1 FROM public.tsdb_annotations) THEN
            DROP TABLE public.tsdb_annotations;
        ELSE
            ALTER TABLE public.tsdb_annotations RENAME TO tsdb_annotations_old;
            ALTER INDEX IF EXISTS public.tsdb_annotations_pkey RENAME TO tsdb_annotations_old_pkey;
            ALTER INDEX IF EXISTS public.idx_tsdb_annotations_tag_time RENAME TO idx_tsdb_annotations_old_tag_time;
            ALTER INDEX IF EXISTS public.idx_tsdb_annotations_uuid RENAME TO idx_tsdb_annotations_old_uuid;
            ALTER SEQUENCE IF EXISTS public.tsdb_annotations_id_seq RENAME TO tsdb_annotations_old_id_seq;
        END IF;
    END IF;
END $$;
