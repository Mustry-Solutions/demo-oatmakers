-- An hourly job compresses each chunk of historian_ts.tsdb_data an hour after it closes.
--
-- The module's compression policy only takes chunks that ended more than compressAfterDays
-- ago (at least one day), and it runs once a day. So one to two and a half days of history
-- stay uncompressed, about 110 MB of rows a day at the demo's rate. A PowerChart Ultra read
-- of a day that is no longer cached reads nearly all of it, because every tag writes into
-- the same pages: about 18 s per day on production's disk, against about 20 ms for a
-- compressed day.
--
-- This is a job of its own, next to the module's policy, because the module sets that
-- policy back to compressAfterDays on every Gateway start. The policy stays as it is and
-- finds nothing left to do. A value written after the hour goes into the compressed chunk,
-- which TimescaleDB supports, and the module's policy compresses it again.
--
-- The job only reads the chunk catalog, so it can be added before the module has created
-- historian_ts.tsdb_data: it finds no chunks until then.
CREATE OR REPLACE PROCEDURE oat_demo.compress_closed_historian_chunks(job_id integer, config jsonb)
LANGUAGE plpgsql AS $$
DECLARE
    chunk regclass;
BEGIN
    FOR chunk IN
        SELECT format('%I.%I', c.chunk_schema, c.chunk_name)::regclass
          FROM timescaledb_information.chunks c
         WHERE c.hypertable_schema = 'historian_ts'
           AND c.hypertable_name = 'tsdb_data'
           AND NOT c.is_compressed
           AND c.range_end_integer <= (extract(epoch FROM now()) * 1000)::bigint - 3600000
         ORDER BY c.range_end_integer
    LOOP
        PERFORM compress_chunk(chunk, if_not_compressed => true);
        RAISE LOG 'compress_closed_historian_chunks: compressed %', chunk;
        -- One transaction per chunk: a failure keeps what is already compressed.
        COMMIT;
    END LOOP;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM timescaledb_information.jobs
                    WHERE proc_schema = 'oat_demo' AND proc_name = 'compress_closed_historian_chunks') THEN
        PERFORM add_job('oat_demo.compress_closed_historian_chunks', INTERVAL '1 hour');
    END IF;
END $$;
