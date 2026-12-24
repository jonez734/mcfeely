-- Reapplied by postoffice --install so role grants stay in sync after upgrades.
-- The installer sets this transaction-local GUC from the validated package config.
-- Approval is read through the reusable BBS Engine member flag helper,
-- not the legacy engine.__member.approved column.
DO $$
DECLARE
    sasl_role TEXT := current_setting('postoffice.sasl_database_role', true);
BEGIN
    IF sasl_role IS NULL OR sasl_role = '' THEN
        RAISE EXCEPTION 'postoffice.sasl_database_role was not set by the installer';
    END IF;

    EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE postoffice.sasl_password FROM %I',
        sasl_role
    );
    EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE engine.__member FROM %I',
        sasl_role
    );
    EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE engine.member, engine.member_flag, engine.map_member_flag FROM %I',
        sasl_role
    );
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO %I',
        current_database(),
        sasl_role
    );
    EXECUTE format(
        'GRANT USAGE ON SCHEMA postoffice, engine TO %I',
        sasl_role
    );
    EXECUTE format(
        'GRANT SELECT (member_moniker, crypt_hash, enabled) '
        'ON TABLE postoffice.sasl_password TO %I',
        sasl_role
    );
    EXECUTE format(
        'GRANT SELECT (moniker, accountexpires) '
        'ON TABLE engine.__member TO %I',
        sasl_role
    );
    EXECUTE format(
        'GRANT EXECUTE ON FUNCTION engine.member_is_approved(text) TO %I',
        sasl_role
    );

    -- Older installs granted the whole SASL table to this legacy role.
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'imapd') THEN
        REVOKE SELECT ON TABLE postoffice.sasl_password FROM imapd;
    END IF;
END $$;
