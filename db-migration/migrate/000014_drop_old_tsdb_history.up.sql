-- Migration 000007 moved the `OatmakersHistory` history in public to the layout of the
-- TimescaleDB Historian 1.0.x and kept the old tables as tsdb_data_old and
-- tsdb_annotations_old. Nothing has read them since: the provider uses public.tsdb_data.
-- Without CASCADE, so the deploy stops here if something did come to depend on them.
DROP TABLE IF EXISTS public.tsdb_data_old;
DROP TABLE IF EXISTS public.tsdb_annotations_old;
