-- The Secrets scene (application.vault): what the Mustry Secrets module records, and
-- a stand-in for the ERP whose API key lives in Vault.

-- The module's audit trail. The gateway's audit profile `Secrets` writes one row for
-- every secret the two Vault providers serve or fail to serve: action is secret-read
-- (from Vault), secret-read-cached, secret-read-stale (the last-known-good copy),
-- secret-read-failed or secret-rotated; action_target is <provider>:<secret>. The
-- module never records a secret's value. Ignition owns the columns.
CREATE TABLE oat_demo.secret_audit (
    audit_events_id     bigserial PRIMARY KEY,
    event_timestamp     timestamptz,
    actor               varchar(255),
    actor_host          varchar(255),
    action              varchar(255),
    action_target       text,
    action_value        text,
    status_code         integer,
    originating_system  varchar(255),
    originating_context integer
);
CREATE INDEX secret_audit_recent ON oat_demo.secret_audit (event_timestamp DESC);

-- Keeps the newest 600 rows: the probe writes two rows every five seconds while
-- somebody looks at the page. Called once a minute by application.vault.
CREATE FUNCTION oat_demo.trim_secret_audit() RETURNS void
LANGUAGE sql AS $$
    DELETE FROM oat_demo.secret_audit WHERE audit_events_id <= (SELECT max(audit_events_id) - 600 FROM oat_demo.secret_audit);
$$;

-- The stand-in ERP. Like a real one it does not keep the API key, only its SHA-256.
-- vault_version is the version Vault gave the key when it was written there.
CREATE TABLE oat_demo.erp_key (
    id            bigserial PRIMARY KEY,
    issued_at     timestamptz NOT NULL DEFAULT now(),
    vault_version integer NOT NULL,
    key_hash      text NOT NULL CHECK (key_hash ~ '^[0-9a-f]{64}$')
);

-- A new key was written to Vault: the ERP learns its hash. Keeps the newest five.
CREATE FUNCTION oat_demo.erp_issue_key(p_version integer, p_hash text) RETURNS void
LANGUAGE sql AS $$
    INSERT INTO oat_demo.erp_key (vault_version, key_hash) VALUES (p_version, p_hash);
    DELETE FROM oat_demo.erp_key WHERE id <= (SELECT max(id) - 5 FROM oat_demo.erp_key);
$$;

-- Sign in with a key, given as its hash. The ERP accepts its newest key, and the one
-- before it for a minute after a rotation, as a real rotation overlaps the two.
-- Returns one row: accepted, the Vault version of that key (NULL when the ERP has
-- never seen it) and whether it is the newest.
CREATE FUNCTION oat_demo.erp_sign_in(p_hash text)
RETURNS TABLE (accepted boolean, vault_version integer, newest boolean)
LANGUAGE sql STABLE AS $$
    WITH ranked AS (
        SELECT k.key_hash, k.vault_version, row_number() OVER (ORDER BY k.id DESC) AS place,
               first_value(k.issued_at) OVER (ORDER BY k.id DESC) AS newest_at
          FROM oat_demo.erp_key k)
    SELECT coalesce(bool_or(place = 1 OR (place = 2 AND newest_at > now() - interval '60 seconds')), false),
           max(r.vault_version), coalesce(bool_or(place = 1), false)
      FROM ranked r WHERE r.key_hash = p_hash;
$$;
