-- Leaves the chunks it compressed as they are: the module's policy would have compressed
-- them too, a day or two later.
DO $$
DECLARE
    j integer;
BEGIN
    FOR j IN SELECT job_id FROM timescaledb_information.jobs
              WHERE proc_schema = 'oat_demo' AND proc_name = 'compress_closed_historian_chunks' LOOP
        PERFORM delete_job(j);
    END LOOP;
END $$;

DROP PROCEDURE IF EXISTS oat_demo.compress_closed_historian_chunks(integer, jsonb);
