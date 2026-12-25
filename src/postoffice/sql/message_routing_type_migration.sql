-- Rename the persisted routing channel without losing existing rules.
-- Fresh installs already create message_type, so this is a no-op there.
DO $migration$
DECLARE
    has_old_column BOOLEAN;
    has_new_column BOOLEAN;
BEGIN
    IF to_regclass('postoffice.message_routing') IS NOT NULL THEN
        SELECT EXISTS (
            SELECT 1
              FROM information_schema.columns
             WHERE table_schema = 'postoffice'
               AND table_name = 'message_routing'
               AND column_name = 'notification_type'
        ) INTO has_old_column;
        SELECT EXISTS (
            SELECT 1
              FROM information_schema.columns
             WHERE table_schema = 'postoffice'
               AND table_name = 'message_routing'
               AND column_name = 'message_type'
        ) INTO has_new_column;

        IF has_old_column AND NOT has_new_column THEN
            ALTER TABLE postoffice.message_routing
                RENAME COLUMN notification_type TO message_type;
        ELSIF has_old_column AND has_new_column THEN
            UPDATE postoffice.message_routing
               SET message_type = COALESCE(message_type, notification_type);
            ALTER TABLE postoffice.message_routing
                DROP COLUMN notification_type;
        ELSIF NOT has_new_column THEN
            ALTER TABLE postoffice.message_routing
                ADD COLUMN message_type TEXT;
        END IF;
    END IF;
END
$migration$;
