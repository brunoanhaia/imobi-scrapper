-- Applied by scripts/db-entrypoint.sh after the server is ready. The wrapper injects the
-- bootstrap/app passwords as psql variables, so the secrets never reach the command line.
ALTER ROLE :"bootstrap_user" WITH PASSWORD :'bootstrap_password';
\set app_user_sql :'app_user'

SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE',
    :app_user_sql
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :app_user_sql)
\gexec

ALTER ROLE :"app_user"
    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
GRANT pg_signal_backend TO :"app_user";

-- Migrate objects created by the old bootstrap role (superuser deployments) to the app role,
-- so the least-privilege connection can read and write them.
SELECT format(
    'ALTER %s %I.%I OWNER TO %I',
    CASE c.relkind
        WHEN 'S' THEN 'SEQUENCE'
        WHEN 'm' THEN 'MATERIALIZED VIEW'
        WHEN 'v' THEN 'VIEW'
        ELSE 'TABLE'
    END,
    n.nspname,
    c.relname,
    :app_user_sql
)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relowner = :'bootstrap_user'::regrole
  AND c.relkind IN ('r', 'p', 'f', 'S', 'm', 'v')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
  -- Owned sequences follow their table; altering them directly can fail.
  AND NOT (
      c.relkind = 'S' AND EXISTS (
          SELECT 1 FROM pg_depend d
          WHERE d.objid = c.oid
            AND d.classid = 'pg_class'::regclass
            AND d.refclassid = 'pg_class'::regclass
            AND d.deptype IN ('a', 'i')
      )
  )
\gexec

ALTER DATABASE :"db_name" OWNER TO :"app_user";
ALTER SCHEMA public OWNER TO :"app_user";
