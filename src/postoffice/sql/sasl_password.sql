-- sasl_password.sql
-- SHA-512 crypt hashes used for independent IMAP/SMTP SASL authentication.

CREATE TABLE IF NOT EXISTS postoffice.sasl_password (
    member_moniker CITEXT PRIMARY KEY
        REFERENCES engine.__member(moniker)
        ON UPDATE CASCADE ON DELETE CASCADE,
    crypt_hash TEXT NOT NULL,
    enabled BOOLEAN DEFAULT TRUE,
    datecreated TIMESTAMPTZ DEFAULT NOW(),
    dateupdated TIMESTAMPTZ DEFAULT NOW(),
    updated_by TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sasl_password_enabled
    ON postoffice.sasl_password(enabled)
    WHERE enabled = TRUE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postoffice') THEN
        GRANT ALL ON postoffice.sasl_password TO postoffice;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'imapd') THEN
        GRANT SELECT ON postoffice.sasl_password TO imapd;
    END IF;
END $$;
