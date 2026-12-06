"""insights blueprint: aggregation queries Q11-Q20 and table row counts.

Owner: BE-2. Contract: docs/CONTRACT.md section 8.8.
"""
import psycopg
from flask import Blueprint, current_app, render_template

from app.db import error_message, query_one, query_table, rollback
from app.insights_queries import QUERIES, TABLE_COUNTS_SQL, TABLES

bp = Blueprint("insights", __name__)


@bp.route("/insights")
def index():
    """GET /insights - template insights/index.html. Contract 8.8.1."""
    queries = []
    for item in QUERIES:
        columns, rows, error = [], [], None
        try:
            # The SQL is a fixed text of insights_queries.py (no parameters).
            columns, rows = query_table(item["sql"])
        except psycopg.Error as exc:
            rollback()      # leave the failed transaction so the next query can run
            current_app.logger.warning("Insights query Q%s failed: %s", item["id"], exc)
            error = error_message(exc)
        queries.append({
            "id": item["id"],
            "title": item["title"],
            "description": item["description"],
            "sql": item["sql"],
            "columns": columns,
            "rows": rows,
            "chart": item["chart"],
            "error": error,
        })

    counts = query_one(TABLE_COUNTS_SQL)
    table_counts = [{"table": name, "rows": int(counts[name])} for name in TABLES]

    return render_template("insights/index.html", queries=queries, table_counts=table_counts)
