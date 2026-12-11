DROP TRIGGER prune_visitor_record ON oat_demo.runtime;
DROP FUNCTION oat_demo.prune_visitor_record();
DROP FUNCTION oat_demo.reset_visitor_records(text,text,text);
DROP FUNCTION oat_demo.save_visitor_record(text,text,text,jsonb,boolean);
DROP FUNCTION oat_demo.visitor_records(text,text);
DROP TABLE oat_demo.visitor_record;
