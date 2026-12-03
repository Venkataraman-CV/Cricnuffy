"""Database connection for Turso (libSQL).

The app only ever reads, and the SQL comes from a language model, so every
statement is checked to be a single read-only SELECT/WITH before it is sent.

Turso's read-only transactions need the WebSocket endpoint, and this client's
HTTP transport refuses them outright ("TRANSACTIONS_NOT_SUPPORTED"), so the
guard lives here rather than in a database transaction.
"""

import re

from libsql_client import create_client_sync

# Only a single statement starting with one of these heads is allowed through.
_READ_ONLY_HEADS = {"select", "with"}

# Statements that can write, whatever the leading keyword was.
_WRITE_VERBS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|vacuum|reindex)\b",
    re.IGNORECASE,
)

# String literals and comments, so their contents cannot look like SQL keywords.
_STRING_OR_COMMENT = re.compile(
    r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|--[^\n]*|/\*.*?\*/",
    re.DOTALL,
)


def _is_read_only(sql):
    """True when sql is one statement that can only read."""
    # Blank out literals and comments so a ';' or 'drop' inside them is ignored.
    code = _STRING_OR_COMMENT.sub(" ", sql).strip()
    # A trailing semicolon is a terminator; any other one starts a new statement.
    code = code.rstrip(";").strip()
    if not code or ";" in code:
        return False
    head = code.split(None, 1)[0].lower()
    if head not in _READ_ONLY_HEADS:
        return False
    return not _WRITE_VERBS.search(code)


def run_sql(sql, db_url, auth_token):
    """Run one read-only query against the Turso database."""
    if not _is_read_only(sql):
        raise ValueError(
            "Only a single read-only SELECT or WITH statement is allowed; "
            "write statements are refused."
        )

    client = create_client_sync(url=db_url, auth_token=auth_token)
    try:
        result = client.execute(sql)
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
