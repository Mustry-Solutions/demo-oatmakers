-- The saved chart "Daily average output, last 30 days" of the SQL Historian page shows 7 days.
--
-- With PostgreSQL the SQL Historian loads every value of the range into the gateway's memory and
-- averages there. The demo stores a value about every second since 10 December 2026, so 30 days of
-- three lines take an estimated 2.2 GB from about 9 January 2027: more than the gateway's heap, for
-- one visitor. 7 days take about 0.5 GB. The same chart on the TimescaleDB page keeps its 30 days,
-- although it reads stored values as well: the chart only asks for averages above 2 million values
-- per pen (Mustry-Solutions/ignition-powerchart-ultra-module#55).
--
-- application.historians writes the saved charts once, at a database's first setup, so the chart
-- a database already holds is changed here. On a fresh database the table does not exist yet.
DO $$
BEGIN
    IF to_regclass('public.pcu_sql_chart') IS NULL THEN
        RAISE NOTICE 'public.pcu_sql_chart does not exist yet: nothing to change.';
        RETURN;
    END IF;
    UPDATE public.pcu_sql_chart
       SET title = 'Daily average output, last 7 days',
           chart_state = (chart_state::jsonb || jsonb_build_object(
               'start', (chart_state::jsonb ->> 'end')::bigint - 7::bigint * 86400000,
               'expr', jsonb_build_object('from', 'now-7d', 'to', 'now')))::text,
           revision = revision + 1
     WHERE chart_id = 'demoDailyOut0001'
       AND chart_state::jsonb #>> '{expr,from}' = 'now-30d';
END $$;
