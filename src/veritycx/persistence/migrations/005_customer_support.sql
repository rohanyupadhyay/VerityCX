-- Immutable synthetic customer context and one-use fresh-widget selection capabilities.
ALTER TABLE support_app.conversations
 ADD COLUMN customer_id text,
 ADD COLUMN customer_source_id text,
 ADD COLUMN customer_name text,
 ADD CONSTRAINT conversations_customer_binding_check CHECK (
   (customer_id IS NULL AND customer_source_id IS NULL AND customer_name IS NULL)
   OR (length(customer_id) BETWEEN 1 AND 200 AND customer_id IS NOT NULL
       AND length(customer_source_id) BETWEEN 1 AND 200 AND customer_source_id IS NOT NULL
       AND length(customer_name) BETWEEN 1 AND 300 AND customer_name IS NOT NULL)
 );

CREATE TABLE support_app.customer_selections (
 ticket_hash text PRIMARY KEY CHECK (ticket_hash ~ '^[0-9a-f]{64}$'),
 base_url text NOT NULL,
 account_id bigint NOT NULL CHECK (account_id>0),
 inbox_id bigint NOT NULL CHECK (inbox_id>0),
 contact_id bigint NOT NULL CHECK (contact_id>0),
 customer_id text,
 customer_source_id text,
 customer_name text,
 conversation_id uuid UNIQUE REFERENCES support_app.conversations(id) ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '15 minutes',
 CONSTRAINT customer_selections_binding_check CHECK (
   (customer_id IS NULL AND customer_source_id IS NULL AND customer_name IS NULL)
   OR (customer_id IS NOT NULL AND customer_source_id IS NOT NULL AND customer_name IS NOT NULL)
 )
);
CREATE INDEX customer_selections_expiry ON support_app.customer_selections(expires_at)
 WHERE conversation_id IS NULL;

ALTER TABLE support_app.query_rewrites
 DROP CONSTRAINT query_rewrites_prompt_version_check,
 ADD CONSTRAINT query_rewrites_prompt_version_check CHECK (prompt_version IN (1,2,3,4));
ALTER TABLE support_app.audit
 DROP CONSTRAINT audit_prompt_version_check,
 ADD CONSTRAINT audit_prompt_version_check CHECK (prompt_version IN (1,2,3,4));
