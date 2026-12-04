"""Verify one Aegis PostgreSQL service identity using read-only catalog queries."""

import argparse
from contextlib import closing
import json
import os

import psycopg2
from psycopg2.extras import RealDictCursor


ROLE_CHECKS = """
SELECT
    session_user = current_user AS uses_login_identity,
    NOT EXISTS (
        SELECT FROM pg_catalog.pg_roles
        WHERE (
            rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
            OR rolname IN ('pg_read_all_data', 'pg_write_all_data',
                           'pg_read_server_files', 'pg_write_server_files',
                           'pg_execute_server_program')
        )
        AND pg_catalog.pg_has_role(oid, 'MEMBER')
    ) AS restricted_cluster_role,
    pg_catalog.has_schema_privilege('public', 'USAGE') AS schema_usage,
    pg_catalog.has_schema_privilege('public', 'CREATE') AS schema_create,
    NOT (
        pg_catalog.has_database_privilege(current_database(), 'CREATE,TEMP')
        OR EXISTS (
            SELECT FROM pg_catalog.pg_namespace
            WHERE left(nspname, 3) <> 'pg_' AND nspname <> 'information_schema'
            AND pg_catalog.has_schema_privilege(oid, 'CREATE')
        )
    ) AS no_database_ddl,
    pg_catalog.to_regclass('public.alembic_version') IS NOT NULL AS migration_table_present
"""

RELATION_CHECKS = """
SELECT relkind = 'S' AS is_sequence,
       bool_and(pg_catalog.pg_has_role(relowner, 'USAGE')) AS owns_all,
       bool_or(pg_catalog.pg_has_role(relowner, 'MEMBER')) AS can_assume_owner,
       bool_and(CASE WHEN relkind = 'S' THEN NOT EXISTS (
           SELECT FROM unnest(%(required_sequence)s::text[]) AS p
           WHERE NOT pg_catalog.has_sequence_privilege(oid, p)
       ) ELSE NOT EXISTS (
           SELECT FROM unnest(%(required_table)s::text[]) AS p
           WHERE NOT pg_catalog.has_table_privilege(oid, p)
       ) END) AS has_required_grants,
       bool_or(CASE WHEN relkind = 'S'
           THEN pg_catalog.has_sequence_privilege(oid, %(forbidden_sequence)s)
           ELSE pg_catalog.has_table_privilege(oid, %(forbidden_table)s)
               OR pg_catalog.has_any_column_privilege(oid, %(forbidden_column)s)
       END) AS has_forbidden_grants
FROM pg_catalog.pg_class
WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'S')
GROUP BY relkind = 'S'
"""


def verify_role(connection, role):
    runtime = role == "runtime"
    grants = {
        "required_table": ["SELECT", "INSERT", "UPDATE", "DELETE"] if runtime else ["SELECT"],
        "required_sequence": ["USAGE", "SELECT"] if runtime else ["SELECT"],
        "forbidden_table": "TRUNCATE,REFERENCES,TRIGGER" if runtime else "INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER",
        "forbidden_column": "REFERENCES" if runtime else "INSERT,UPDATE,REFERENCES",
        "forbidden_sequence": "UPDATE" if runtime else "USAGE,UPDATE",
    }
    with connection, connection.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SET LOCAL statement_timeout = '5s'")
        cursor.execute("SET LOCAL search_path = pg_catalog")
        cursor.execute(ROLE_CHECKS)
        role_checks = cursor.fetchone()
        cursor.execute(RELATION_CHECKS, grants)
        relations = {row["is_sequence"]: row for row in cursor.fetchall()}

    checks = {
        key: role_checks[key] for key in
        ("uses_login_identity", "restricted_cluster_role", "schema_usage", "migration_table_present")
    }
    checks["application_tables_and_sequences_present"] = len(relations) == 2
    if role == "migrator":
        checks["can_create_in_application_schema"] = role_checks["schema_create"]
        checks["owns_application_relations"] = bool(relations) and all(
            row["owns_all"] for row in relations.values()
        )
    else:
        checks["no_database_ddl"] = role_checks["no_database_ddl"]
        checks["no_application_ownership"] = not any(row["can_assume_owner"] for row in relations.values())
        checks["required_application_grants"] = bool(relations) and all(
            row["has_required_grants"] for row in relations.values()
        )
        checks["no_excess_application_grants"] = not any(row["has_forbidden_grants"] for row in relations.values())
    return {"role": role, "passed": all(checks.values()), "checks": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("runtime", "migrator", "backup"))
    args = parser.parse_args()
    if not os.environ.get("PGSERVICE"):
        parser.error("Set PGSERVICE to the protected connection alias for this identity.")
    try:
        with closing(psycopg2.connect(connect_timeout=5)) as connection:
            result = verify_role(connection, args.role)
    except psycopg2.Error as exc:
        result = {"role": args.role, "passed": False, "error": exc.pgcode or "connection_failed"}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
