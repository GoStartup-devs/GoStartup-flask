"""Database access layer: psycopg 3 with raw, parameterized SQL.

One connection per request is stored in ``flask.g``. Every connection uses the
``dict_row`` row factory, so a row is a ``dict`` and templates can write
``row.title`` or ``row['title']``.

psycopg opens a transaction implicitly with the first statement. Nothing is
saved until :func:`commit` is called (or a :func:`transaction` block ends
without an exception). At the end of the request :func:`close_db` rolls back
whatever was not committed and closes the connection.

Typical use in a route::

    from psycopg import errors
    from app.db import query_all, query_one, execute, transaction, error_message

    rows = query_all("SELECT skill_id, skill_name FROM skill WHERE category = %s "
                     "ORDER BY skill_name", (category,))

    try:
        with transaction():
            execute("INSERT INTO student_interest (student_id, interest) "
                    "VALUES (%s, %s)", (student_id, interest))
    except errors.UniqueViolation:
        flash("You already listed this interest.", "warning")
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")

Remember: when a query has parameters, a literal percent sign must be written
``%%`` (for example ``LIKE '%%@aui.ma'``); prefer passing ``f"%{q}%"`` as a
parameter for ILIKE searches.
"""
from contextlib import contextmanager

import psycopg
from flask import current_app, g
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row, tuple_row


# --------------------------------------------------------------------------
# Connection management
# --------------------------------------------------------------------------

def conninfo(config=None):
    """Build the libpq connection string from the app configuration."""
    cfg = config if config is not None else current_app.config
    return make_conninfo(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        dbname=cfg["DB_NAME"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
    )


def get_db():
    """Return the request's connection, opening it on first use."""
    if "db" not in g:
        g.db = psycopg.connect(conninfo(), row_factory=dict_row)
    return g.db


def close_db(exc=None):
    """Teardown: roll back anything not committed, then close the connection."""
    conn = g.pop("db", None)
    if conn is None:
        return
    try:
        if not conn.closed:
            conn.rollback()
    finally:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


# --------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------

def query_all(query, params=None):
    """Run a SELECT and return a list of dict rows (possibly empty)."""
    with get_db().cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def query_one(query, params=None):
    """Run a query and return the first dict row, or None.

    Also works for ``INSERT ... RETURNING ...``.
    """
    with get_db().cursor() as cur:
        cur.execute(query, params)
        return cur.fetchone()


def query_value(query, params=None, default=None):
    """Return the first column of the first row, or ``default`` if no row
    (or the value is NULL). Handy for COUNT(*), MAX(...), EXISTS(...)."""
    with get_db().cursor(row_factory=tuple_row) as cur:
        cur.execute(query, params)
        row = cur.fetchone()
    if row is None or row[0] is None:
        return default
    return row[0]


def query_table(query, params=None):
    """Return ``(columns, rows)`` where columns is a list of column names and
    rows is a list of lists (cell values in column order). Used by the
    insights page to render arbitrary result sets generically."""
    with get_db().cursor(row_factory=tuple_row) as cur:
        cur.execute(query, params)
        columns = [col.name for col in cur.description] if cur.description else []
        rows = [list(r) for r in cur.fetchall()] if cur.description else []
    return columns, rows


def execute(query, params=None):
    """Run an INSERT / UPDATE / DELETE and return the number of affected rows.
    Does NOT commit: call commit() or use ``with transaction():``."""
    with get_db().cursor() as cur:
        cur.execute(query, params)
        return cur.rowcount


def execute_many(query, params_seq):
    """Run the same statement for each parameter tuple (e.g. requirement rows)."""
    with get_db().cursor() as cur:
        cur.executemany(query, params_seq)
        return cur.rowcount


# --------------------------------------------------------------------------
# Transactions
# --------------------------------------------------------------------------

def commit():
    """Commit the current transaction.

    Deferred constraint triggers (e.g. the matching trigger on
    project_requirement) run during COMMIT, so commit() itself may raise a
    psycopg error: always call it inside your try block.
    """
    get_db().commit()


def rollback():
    get_db().rollback()


@contextmanager
def transaction():
    """``with transaction(): ...`` commits at the end of the block, or rolls
    back and re-raises if anything (including the COMMIT) fails."""
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def next_id(table, column, **scope):
    """Next integer key ``COALESCE(MAX(column), 0) + 1``.

    The schema has no sequences, so new keys are computed this way.
    Identifiers are composed safely with psycopg.sql; scope values are
    parameters. Examples::

        next_id("student", "student_id")
        next_id("project", "project_id")
        next_id("team", "team_no", project_id=42)     # team_no is per project

    Call it inside the same transaction as the INSERT that uses the value.
    """
    query = sql.SQL("SELECT COALESCE(MAX({col}), 0) + 1 FROM {tbl}").format(
        col=sql.Identifier(column), tbl=sql.Identifier(table))
    params = []
    if scope:
        conditions = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in scope]
        query = query + sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions)
        params = list(scope.values())
    return query_value(query, params, default=1)


def error_message(exc):
    """Human readable message for a psycopg error (the primary message of the
    PostgreSQL error, e.g. the MESSAGE of a RAISE EXCEPTION in a trigger)."""
    diag = getattr(exc, "diag", None)
    if diag is not None and diag.message_primary:
        return diag.message_primary
    return str(exc).strip().splitlines()[0] if str(exc).strip() else "Database error."
