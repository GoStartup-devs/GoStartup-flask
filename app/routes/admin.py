"""admin blueprint: the Database section.

Add, edit and delete rows of any GoStartup table from the browser, without
signing in. The forms are built from the database's own description of each
table (app/admin_schema.py), and every change is a plain parameterized INSERT,
UPDATE or DELETE, so all the constraints and triggers of the schema apply
(and every open page updates live through the trg_realtime_* triggers).

Because it needs no sign-in, the section only opens on the computer that runs
GoStartup (requests from 127.0.0.1 / ::1). Phones and laptops that connect
over the network (run.py --lan, GoStartup --lan) get 403.

    GET       /admin                                 tables and row counts
    GET       /admin/<table>                         rows (search, newest first, pages)
    GET/POST  /admin/<table>/new                     add a row
    GET/POST  /admin/<table>/edit?<key>=<value>...   edit the row with that primary key
    POST      /admin/<table>/delete                  delete the row (key in the form)
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps

import psycopg
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from psycopg import sql

from app import admin_schema as schema
from app.db import error_message, next_id, query_all, query_one, query_value, transaction
from app.utils import paginate

bp = Blueprint("admin", __name__)

PER_PAGE = 25
LOCAL_ADDRESSES = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}


def is_local_request():
    return (request.remote_addr or "") in LOCAL_ADDRESSES


def local_only(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_local_request():
            abort(403, description="The Database section only opens on the computer that runs "
                                   "GoStartup, not over the network.")
        return view(*args, **kwargs)
    return wrapped


def _table_or_404(table):
    if table not in schema.tables():
        abort(404)
    return schema.describe(table)


def _ident(name):
    return sql.Identifier(name)


# --------------------------------------------------------------------------
# Values: text from the form <-> Python values for psycopg
# --------------------------------------------------------------------------

def _parse(column, raw):
    """Convert one submitted field; returns (value, error message or None)."""
    text = (raw or "").strip()
    if text == "":
        return None, None
    kind = column["type"]
    try:
        if kind in schema.INTEGER_TYPES:
            return int(text), None
        if kind in ("numeric", "real", "double precision"):
            return Decimal(text), None
        if kind == "date":
            return date.fromisoformat(text), None
        if kind == "boolean":
            return text.lower() in ("1", "true", "yes", "on", "t"), None
    except (ValueError, InvalidOperation):
        expected = {"date": "a date (YYYY-MM-DD)"}.get(kind, "a number")
        return None, "Enter %s." % expected
    if column["max_length"] and len(text) > column["max_length"]:
        return None, "At most %d characters (now %d)." % (column["max_length"], len(text))
    return text, None


def _display(value):
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _key_from(source, info):
    """Primary-key values of a row from request args or form fields."""
    key = {}
    for name in info["pk"]:
        column = next(c for c in info["columns"] if c["name"] == name)
        value, problem = _parse(column, source.get(name))
        if value is None or problem:
            abort(404)
        key[name] = value
    return key


def _where(key):
    return sql.SQL(" AND ").join(sql.SQL("{} = %s").format(_ident(k)) for k in key), list(key.values())


def _choices(info):
    """Drop-down options for the foreign-key columns of a table."""
    lists = {}
    for column in info["columns"]:
        if column["ref"] and column["ref"] not in lists:
            lists[column["ref"]] = schema.options(column["ref"])
    return lists


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

@bp.route("/admin")
@local_only
def index():
    """GET /admin - every table with its row count."""
    groups = []
    for group, items in schema.grouped_tables():
        rows = []
        for table, label in items:
            count = query_value(sql.SQL("SELECT COUNT(*) FROM {}").format(_ident(table)), default=0)
            rows.append({"table": table, "label": label, "count": count,
                         "note": schema.NOTES.get(table)})
        groups.append({"name": group, "tables": rows})
    return render_template("admin/index.html", groups=groups)


@bp.route("/admin/<table>")
@local_only
def table_rows(table):
    """GET /admin/<table>?q=&order=desc|asc&page= - the rows of one table."""
    info = _table_or_404(table)
    q = (request.args.get("q") or "").strip()[:100]
    order = "asc" if request.args.get("order") == "asc" else "desc"

    where, params = sql.SQL(""), []
    if q:
        # Search the text columns (ILIKE) and, for a number, the integer columns (=)
        tests = [sql.SQL("{}::text ILIKE %s").format(_ident(c["name"])) for c in info["columns"]
                 if c["type"] in ("character varying", "text", "character", "date")]
        params = ["%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"] * len(tests)
        if q.lstrip("-").isdigit():
            ints = [c["name"] for c in info["columns"] if c["type"] in schema.INTEGER_TYPES]
            tests += [sql.SQL("{} = %s").format(_ident(n)) for n in ints]
            params += [int(q)] * len(ints)
        if tests:
            where = sql.SQL(" WHERE ") + sql.SQL(" OR ").join(tests)

    total = query_value(sql.SQL("SELECT COUNT(*) FROM {}{}").format(_ident(table), where), params, 0)
    pagination = paginate(total, request.args.get("page", 1, type=int), PER_PAGE)
    direction = sql.SQL("ASC") if order == "asc" else sql.SQL("DESC")
    order_by = sql.SQL(", ").join(sql.SQL("{} {}").format(_ident(k), direction)
                                  for k in (info["pk"] or [info["columns"][0]["name"]]))
    rows = query_all(sql.SQL("SELECT * FROM {}{} ORDER BY {} LIMIT %s OFFSET %s").format(
        _ident(table), where, order_by), params + [PER_PAGE, pagination["offset"]])

    # Readable names next to foreign-key ids (only for the ids on this page)
    labels = {}
    for column in info["columns"]:
        if column["ref"]:
            ids = {r[column["name"]] for r in rows if r[column["name"]] is not None}
            if ids:
                labels[column["name"]] = {v: text for v, text in schema.options(column["ref"]) if v in ids}

    params_out = {k: v for k, v in (("q", q), ("order", order if order == "asc" else "")) if v}
    return render_template("admin/table.html", info=info, rows=rows, labels=labels, q=q, order=order,
                           pagination=pagination, params=params_out, display=_display)


def _form_page(info, mode, values, errors, db_error=None, key=None, status=200):
    return render_template("admin/form.html", info=info, mode=mode, values=values, errors=errors,
                           db_error=db_error, key=key, choices=_choices(info)), status


def _read_form(info, include_pk=True):
    values, parsed, errors = {}, {}, {}
    for column in info["columns"]:
        if column["is_pk"] and not include_pk:
            continue
        raw = request.form.get(column["name"], "")
        values[column["name"]] = raw
        value, problem = _parse(column, raw)
        if problem:
            errors[column["name"]] = problem
        parsed[column["name"]] = value
    return values, parsed, errors


@bp.route("/admin/<table>/new", methods=["GET", "POST"])
@local_only
def new_row(table):
    """GET/POST /admin/<table>/new - add a row."""
    info = _table_or_404(table)
    if request.method == "GET":
        # Prefill from the query string (for example ?student_id=5 from a link)
        values = {c["name"]: request.args.get(c["name"], "") for c in info["columns"]}
        return _form_page(info, "new", values, {})

    values, parsed, errors = _read_form(info)
    if errors:
        return _form_page(info, "new", values, errors, status=400)
    try:
        with transaction():
            # Integer keys left empty get the next number (per scope for composite keys)
            for column in info["columns"]:
                if column["auto"] and parsed[column["name"]] is None:
                    scope = {k: parsed[k] for k in info["pk"] if k != column["name"]}
                    if any(v is None for v in scope.values()):
                        continue   # the database will report the missing key column
                    parsed[column["name"]] = next_id(table, column["name"], **scope)
            names = [c["name"] for c in info["columns"]
                     if not (parsed[c["name"]] is None and c["has_default"])]
            statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                _ident(table), sql.SQL(", ").join(_ident(n) for n in names),
                sql.SQL(", ").join(sql.Placeholder() * len(names)))
            query_one(statement + (sql.SQL(" RETURNING {}").format(
                sql.SQL(", ").join(_ident(k) for k in info["pk"])) if info["pk"] else sql.SQL("")),
                [parsed[n] for n in names])
    except psycopg.Error as e:
        return _form_page(info, "new", values, {}, db_error=_explain(e), status=400)
    key_text = ", ".join("%s %s" % (k, _display(parsed.get(k))) for k in info["pk"])
    flash("Added a row to %s%s." % (info["label"], " (" + key_text + ")" if key_text else ""), "success")
    if request.form.get("again"):
        return redirect(url_for("admin.new_row", table=table))
    return redirect(url_for("admin.table_rows", table=table))


@bp.route("/admin/<table>/edit", methods=["GET", "POST"])
@local_only
def edit_row(table):
    """GET/POST /admin/<table>/edit?<primary key columns> - edit one row."""
    info = _table_or_404(table)
    if not info["pk"]:
        abort(404)
    key = _key_from(request.args, info)
    where, key_params = _where(key)
    row = query_one(sql.SQL("SELECT * FROM {} WHERE {}").format(_ident(table), where), key_params)
    if row is None:
        abort(404)

    if request.method == "GET":
        values = {c["name"]: _display(row[c["name"]]) for c in info["columns"]}
        return _form_page(info, "edit", values, {}, key=key)

    values, parsed, errors = _read_form(info, include_pk=False)
    values.update({k: _display(v) for k, v in key.items()})
    if errors:
        return _form_page(info, "edit", values, errors, key=key, status=400)
    names = [c["name"] for c in info["columns"] if not c["is_pk"]]
    if not names:
        flash("This table has only key columns: nothing to edit.", "info")
        return redirect(url_for("admin.table_rows", table=table))
    try:
        with transaction():
            statement = sql.SQL("UPDATE {} SET {} WHERE {}").format(
                _ident(table),
                sql.SQL(", ").join(sql.SQL("{} = %s").format(_ident(n)) for n in names), where)
            query_one(statement + sql.SQL(" RETURNING 1"), [parsed[n] for n in names] + key_params)
    except psycopg.Error as e:
        return _form_page(info, "edit", values, {}, db_error=_explain(e), key=key, status=400)
    flash("Saved the changes to %s." % info["label"], "success")
    return redirect(url_for("admin.table_rows", table=table))


@bp.route("/admin/<table>/delete", methods=["POST"])
@local_only
def delete_row(table):
    """POST /admin/<table>/delete - delete the row whose key is in the form."""
    info = _table_or_404(table)
    if not info["pk"]:
        abort(404)
    key = _key_from(request.form, info)
    where, key_params = _where(key)
    try:
        with transaction():
            row = query_one(sql.SQL("DELETE FROM {} WHERE {} RETURNING 1").format(_ident(table), where),
                            key_params)
    except psycopg.Error as e:
        flash("Not deleted: %s" % _explain(e), "danger")
        return redirect(url_for("admin.table_rows", table=table))
    if row is None:
        flash("That row was already gone.", "info")
    else:
        flash("Deleted the row from %s (related rows that depend on it were deleted too)."
              % info["label"], "success")
    return redirect(request.form.get("next") or url_for("admin.table_rows", table=table))


def _explain(error):
    """PostgreSQL's message, plus its detail line when there is one."""
    message = error_message(error)
    diag = getattr(error, "diag", None)
    detail = diag.message_detail if diag is not None else None
    constraint = diag.constraint_name if diag is not None else None
    text = message
    if detail:
        text += " " + detail
    if constraint and constraint not in text:
        text += " (constraint %s)" % constraint
    return text
