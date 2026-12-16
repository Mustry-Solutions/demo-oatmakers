-- The TimescaleDB Historian provider `Timescale` (schema historian_ts) gets one-day chunks
-- instead of the module's seven days.
--
-- A chunk compresses only once all of it is older than the provider's compressAfterDays (1),
-- and the compression policy runs once a day: with one-day chunks a day's history is
-- compressed two to three days after it began, instead of up to two weeks and more with
-- seven-day chunks. The uncompressed part also stays small: at the
-- demo's 2.3 million rows a day, one seven-day chunk grew to 12 million rows and 1.7 GB, and
-- every PowerChart Ultra read that walks it got slower as it filled.
--
-- It changes only chunks made from now on. The module creates the hypertable with seven-day
-- chunks and leaves the width alone after that (1.0.22). A database where the module has not
-- run yet has no hypertable, so this does nothing there and the module's seven days apply.
DO $$
BEGIN
    IF to_regclass('historian_ts.tsdb_data') IS NULL THEN
        RAISE NOTICE 'historian_ts.tsdb_data does not exist yet: the module creates it with seven-day chunks.';
    ELSE
        PERFORM set_chunk_time_interval('historian_ts.tsdb_data', 86400000::bigint);
    END IF;
END $$;
