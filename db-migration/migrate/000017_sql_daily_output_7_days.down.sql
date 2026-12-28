-- Back to 30 days, as before 000017.
DO $$
BEGIN
    IF to_regclass('public.pcu_sql_chart') IS NULL THEN
        RAISE NOTICE 'public.pcu_sql_chart does not exist yet: nothing to change.';
        RETURN;
    END IF;
    UPDATE public.pcu_sql_chart
       SET title = 'Daily average output, last 30 days',
           chart_state = (chart_state::jsonb || jsonb_build_object(
               'start', (chart_state::jsonb ->> 'end')::bigint - 30::bigint * 86400000,
               'expr', jsonb_build_object('from', 'now-30d', 'to', 'now')))::text,
           revision = revision + 1
     WHERE chart_id = 'demoDailyOut0001'
       AND chart_state::jsonb #>> '{expr,from}' = 'now-7d';
END $$;
