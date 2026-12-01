import sqlite3
from pathlib import Path


def run_sql(sql, db_path):
    """Run one read-only query against the database.

    The app only ever reads, and the SQL comes from a language model, so the
    connection is opened read-only: a stray INSERT, UPDATE, DROP or ATTACH in
    generated SQL fails instead of changing the archive.
    """
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        cursor = conn.cursor()
        cursor.execute(sql)
        rows = cursor.fetchall()
        columns = [col[0] for col in cursor.description]
        return columns, rows
    finally:
        conn.close()


def rows_to_columns(rows, columns):
    columns_data = {}
    for i, col in enumerate(columns):
        columns_data[col] = [row[i] for row in rows]
    return columns_data
