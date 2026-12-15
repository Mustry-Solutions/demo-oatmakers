-- What the two notification channels of the demo received (application.notify).
-- The gateway's own WebDev endpoint is the receiver of both webhook profiles, so
-- every delivery attempt of the Mustry Alarm Notifications module lands here,
-- with the answer it was given. The acknowledgement token of a delivered message
-- stays in this table: the page acknowledges through the gateway, never the browser.
CREATE TABLE oat_demo.notification (
    id          bigserial PRIMARY KEY,
    received_at timestamptz NOT NULL DEFAULT now(),
    channel     text NOT NULL CHECK (channel IN ('control-room','on-call')),
    answered    integer NOT NULL,
    attempt     integer NOT NULL,
    event_id    text NOT NULL,
    summary     text NOT NULL,
    display_path text NOT NULL DEFAULT '',
    priority    text NOT NULL DEFAULT '',
    alarm_count integer NOT NULL DEFAULT 1,
    recipient   text NOT NULL DEFAULT '',
    ack_token   text,
    acked_at    timestamptz
);
CREATE INDEX notification_recent ON oat_demo.notification (received_at DESC);

-- Store one attempt and return its number: the attempts on a channel for the same
-- alarm event in the last two minutes, this one included. Keeps the newest 400 rows.
CREATE FUNCTION oat_demo.record_notification(p_channel text, p_answered integer, p_event text, p_summary text,
        p_path text, p_priority text, p_count integer, p_recipient text, p_token text) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    v_attempt integer;
BEGIN
    SELECT count(*) + 1 INTO v_attempt FROM oat_demo.notification
     WHERE channel = p_channel AND event_id = p_event AND received_at > now() - interval '2 minutes';
    INSERT INTO oat_demo.notification (channel, answered, attempt, event_id, summary, display_path, priority, alarm_count, recipient, ack_token)
    VALUES (p_channel, p_answered, v_attempt, left(p_event, 80), left(p_summary, 400), left(p_path, 200), left(p_priority, 20),
            greatest(coalesce(p_count, 1), 1), left(p_recipient, 80), CASE WHEN p_answered = 200 THEN left(p_token, 200) END);
    DELETE FROM oat_demo.notification WHERE id <= (SELECT max(id) - 400 FROM oat_demo.notification);
    RETURN v_attempt;
END $$;
