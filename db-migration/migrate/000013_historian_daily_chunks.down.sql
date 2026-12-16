-- Back to the module's seven-day chunks, for chunks made from now on.
DO $$
BEGIN
    IF to_regclass('historian_ts.tsdb_data') IS NOT NULL THEN
        PERFORM set_chunk_time_interval('historian_ts.tsdb_data', 604800000::bigint);
    END IF;
END $$;
