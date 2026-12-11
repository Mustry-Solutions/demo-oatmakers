-- What a visitor changes on the planning, team, handover and recipe pages.
-- The demo is public and these pages take free text, so a change is shown back
-- only to the visitor who made it: the starting records live in the project
-- (application.records), and this table holds each visitor's own versions of
-- them on top. A deleted starting record is a row with deleted = true.
CREATE TABLE oat_demo.visitor_record (
 visitor text NOT NULL CHECK(length(visitor) BETWEEN 1 AND 160),
 kind text NOT NULL CHECK(kind IN ('calendar','schedule','roster','user','holiday','handover','recipe')),
 id text NOT NULL CHECK(length(id) BETWEEN 1 AND 160),
 body jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(octet_length(body::text) <= 32768),
 deleted boolean NOT NULL DEFAULT false,
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (visitor, kind, id)
);
CREATE INDEX ON oat_demo.visitor_record(updated_at);

CREATE FUNCTION oat_demo.visitor_records(p_visitor text,p_kind text)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT COALESCE(jsonb_agg(jsonb_build_object('id',id,'body',body,'deleted',deleted) ORDER BY updated_at,id),'[]'::jsonb)
 FROM oat_demo.visitor_record WHERE visitor=p_visitor AND kind=p_kind;
$$;

-- One visitor keeps at most 300 records and 1 MB. A visitor is only as real as a browser's
-- device id, so the table as a whole has a ceiling too: beyond 5,000 records the least
-- recently changed ones go first, whoever they belong to.
CREATE FUNCTION oat_demo.save_visitor_record(p_visitor text,p_kind text,p_id text,p_body jsonb,p_deleted boolean DEFAULT false)
RETURNS jsonb LANGUAGE plpgsql AS $$
BEGIN
 IF p_visitor IS NULL OR p_kind IS NULL OR p_id IS NULL OR btrim(p_id)='' THEN
  RAISE EXCEPTION 'A record needs a visitor, a kind and a name';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM oat_demo.visitor_record WHERE visitor=p_visitor AND kind=p_kind AND id=p_id)
    AND (SELECT count(*) FROM oat_demo.visitor_record WHERE visitor=p_visitor)>=300 THEN
  RAISE EXCEPTION 'This demo keeps at most 300 changes per visitor';
 END IF;
 IF (SELECT COALESCE(sum(octet_length(body::text)),0) FROM oat_demo.visitor_record
     WHERE visitor=p_visitor AND NOT (kind=p_kind AND id=p_id))
    + octet_length(COALESCE(p_body,'{}'::jsonb)::text) > 1048576 THEN
  RAISE EXCEPTION 'This demo keeps at most 1 MB of changes per visitor';
 END IF;
 INSERT INTO oat_demo.visitor_record(visitor,kind,id,body,deleted)
 VALUES(p_visitor,p_kind,p_id,COALESCE(p_body,'{}'::jsonb),COALESCE(p_deleted,false))
 ON CONFLICT (visitor,kind,id) DO UPDATE
 SET body=EXCLUDED.body,deleted=EXCLUDED.deleted,updated_at=clock_timestamp();
 DELETE FROM oat_demo.visitor_record v
 USING (SELECT visitor,kind,id FROM oat_demo.visitor_record ORDER BY updated_at DESC,visitor,kind,id OFFSET 5000) old
 WHERE (v.visitor,v.kind,v.id)=(old.visitor,old.kind,old.id);
 RETURN jsonb_build_object('id',p_id,'deleted',COALESCE(p_deleted,false));
END;
$$;

-- Back to the starting records: one record, one kind (p_id NULL) or everything (p_kind NULL).
CREATE FUNCTION oat_demo.reset_visitor_records(p_visitor text,p_kind text DEFAULT NULL,p_id text DEFAULT NULL)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE removed integer;
BEGIN
 DELETE FROM oat_demo.visitor_record
 WHERE visitor=p_visitor AND (p_kind IS NULL OR kind=p_kind) AND (p_id IS NULL OR id=p_id);
 GET DIAGNOSTICS removed = ROW_COUNT;
 RETURN removed;
END;
$$;

-- A visitor's changes are kept for 30 days after the last one to that record.
CREATE FUNCTION oat_demo.prune_visitor_record()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.last_tick IS NOT NULL THEN
  DELETE FROM oat_demo.visitor_record WHERE updated_at<NEW.last_tick-interval '30 days';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER prune_visitor_record AFTER UPDATE OF last_tick ON oat_demo.runtime
FOR EACH ROW EXECUTE FUNCTION oat_demo.prune_visitor_record();
