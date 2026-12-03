"""Database connection for Turso (libSQL).

The app only ever reads, and the SQL comes from a language model, so we rely
on Turso's built-in read-only transaction mode for safety.
"""

from libsql_client import create_client_sync


def run_sql(sql, db_url, auth_token):
    """Run one read-only query against the Turso database."""
    client = create_client_sync(url=db_url, auth_token=auth_token)
    try:
        # Execute in a read-only transaction for safety
        with client.transaction("read") as tx:
            result = tx.execute(sql)
            if result is None:
                return [], []
            # libsql_client ResultSet has .rows (list of tuples) and .columns (list of names)
            rows = [tuple(row) for row in result.rows] if result.rows else []
            columns = result.columns if result.columns else []
            return columns, rows
    finally:
        client.close()


def rows_to_columns(rows, columns):
    columns_data = {}
    for i, col in enumerate(columns):
        columns_data[col] = [row[i] for row in rows]
    return columns_data
