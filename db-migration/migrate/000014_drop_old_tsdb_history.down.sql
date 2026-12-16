-- The rows 000014 dropped cannot come back from here: restore them from a backup if they are
-- ever needed. 000007's down migration already skips the old tables when they are gone.
DO $$
BEGIN
    RAISE NOTICE 'public.tsdb_data_old and public.tsdb_annotations_old are not restored.';
END $$;
