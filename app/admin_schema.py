"""Schema reader for the Database section (app/routes/admin.py).

Everything about a table is read from PostgreSQL's catalog at every request:
columns and types, NOT NULL, the primary key, foreign keys and CHECK rules.
So the forms always follow the real database: a column added with ALTER TABLE
in psql shows up in the add/edit forms at once, without restarting the app.

Identifiers are never formatted from user input: a table name is only used
after it was found in the catalog (tables()), and SQL is composed with
psycopg.sql.Identifier.
"""
import re

from psycopg import sql

from app.db import query_all

# The 16 GoStartup tables, grouped and named for the index page.
# Any other table found in the database is listed under "Other tables".
GROUPS = [
    ("People", [("student", "Students"), ("student_interest", "Student interests"),
                ("student_skill", "Student skills"), ("faculty", "Faculty members"),
                ("endorsement", "Endorsements")]),
    ("Skills", [("skill", "Skills catalog")]),
    ("Projects", [("project", "Projects"), ("student_project", "Student projects (course)"),
                  ("startup_project", "Startup projects (company)"),
                  ("project_requirement", "Project requirements"), ("team", "Teams"),
                  ("membership", "Team members"), ("application", "Applications")]),
    ("Sponsors", [("sponsor", "Sponsors"), ("organization", "Organizations")]),
    ("Notifications", [("notification", "Notifications")]),
]
FRIENDLY = {name: label for _, tables in GROUPS for name, label in tables}

# Short guidance shown on a table's pages (rules that are not obvious from the columns)
NOTES = {
    "student": "The email must end with @aui.ma. Students can also register themselves from the "
               "Create account page.",
    "faculty": "Every faculty member is also a sponsor: first add a row in Sponsors with type "
               "'faculty', then choose it here.",
    "organization": "Every organization is also a sponsor: first add a row in Sponsors with type "
                    "'organization', then choose it here.",
    "project": "A project also needs its subtype row (Student projects or Startup projects) and "
               "its required skills (Project requirements). The New project page does all of "
               "this in one step. Requirements of an open project notify the matching students "
               "(trigger trg_requirement_match).",
    "project_requirement": "Adding a requirement to an open project notifies every student who "
                           "now qualifies (deferred trigger trg_requirement_match).",
    "student_skill": "Adding or raising a skill notifies the student about open projects they "
                     "now qualify for (trigger trg_student_skill_match).",
    "application": "trg_application_guard checks every new application: the project must be "
                   "open, its deadline not passed, and the student not its creator or a member.",
    "membership": "The team (project and team number) must exist in Teams first.",
    "notification": "Type 'system' needs a content text and no related project; the other types "
                    "need a related project and no content. Notification numbers count per "
                    "student: leave the number empty to get the next one.",
    "team": "Team numbers count per project: leave the number empty to get the next one.",
}

# How rows of a referenced table are shown in drop-down lists
OPTION_SQL = {
    "student": "SELECT student_id AS value, student_id || ' - ' || first_name || ' ' || last_name "
               "AS label FROM student ORDER BY student_id",
    "skill": "SELECT skill_id AS value, skill_name || ' (' || category || ')' AS label "
             "FROM skill ORDER BY skill_name",
    "project": "SELECT project_id AS value, project_id || ' - ' || title AS label "
               "FROM project ORDER BY project_id",
    "faculty": "SELECT faculty_id AS value, faculty_id || ' - ' || faculty_name AS label "
               "FROM faculty ORDER BY faculty_id",
    "sponsor": "SELECT s.sponsor_id AS value, s.sponsor_id || ' - ' || "
               "COALESCE(f.faculty_name, o.org_name, '(no faculty or organization yet)') || "
               "' [' || s.sponsor_type || ']' AS label FROM sponsor AS s "
               "LEFT JOIN faculty AS f ON f.sponsor_id = s.sponsor_id "
               "LEFT JOIN organization AS o ON o.sponsor_id = s.sponsor_id ORDER BY s.sponsor_id",
    "organization": "SELECT org_id AS value, org_id || ' - ' || org_name AS label "
                    "FROM organization ORDER BY org_id",
}

INTEGER_TYPES = {"integer", "smallint", "bigint"}
NUMBER_TYPES = INTEGER_TYPES | {"numeric", "real", "double precision"}


def tables():
    """Names of the tables of the public schema (the only names the section accepts)."""
    rows = query_all("SELECT c.relname AS name FROM pg_class AS c "
                     "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
                     "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') ORDER BY c.relname")
    return [r["name"] for r in rows]


def grouped_tables():
    """[(group, [(table, label)])] for the index page, plus any unknown tables."""
    existing = set(tables())
    groups = [(group, [(t, label) for t, label in items if t in existing]) for group, items in GROUPS]
    others = sorted(existing - set(FRIENDLY))
    if others:
        groups.append(("Other tables", [(t, t) for t in others]))
    return [(g, items) for g, items in groups if items]


def label(table):
    return FRIENDLY.get(table, table)


def _check_rules(table):
    rows = query_all("SELECT conname AS name, pg_get_constraintdef(oid) AS rule FROM pg_constraint "
                     "WHERE conrelid = %s::regclass AND contype = 'c' ORDER BY conname", (table,))
    return rows


def _choices_from_rule(rule, data_type):
    """Allowed values of a CHECK such as  status IN ('open', 'in_progress', 'completed')."""
    match = re.search(r"ARRAY\[(.*?)\]", rule)
    if not match:
        return None
    body = match.group(1)
    if data_type in NUMBER_TYPES:
        values = re.findall(r"-?\d+", body)
        return [int(v) for v in values] or None
    values = re.findall(r"'((?:[^']|'')*)'", body)
    return [v.replace("''", "'") for v in values] or None


def describe(table):
    """Everything the forms need about one table.

    Returns {"name", "label", "note", "columns": [...], "pk": [...], "rules": [...]}
    where each column is a dict: name, type, nullable, max_length, is_pk, auto
    (integer key filled with MAX+1 when left empty), ref (referenced table or
    None), choices (allowed values or None), min, max, rules (CHECK texts).
    """
    cols = query_all(
        "SELECT column_name AS name, data_type AS type, is_nullable = 'YES' AS nullable, "
        "character_maximum_length AS max_length, column_default AS default_value "
        "FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s "
        "ORDER BY ordinal_position", (table,))
    pk = [r["name"] for r in query_all(
        "SELECT a.attname AS name FROM pg_index AS i "
        "JOIN pg_attribute AS a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey) "
        "WHERE i.indrelid = %s::regclass AND i.indisprimary "
        "ORDER BY array_position(i.indkey, a.attnum)", (table,))]
    fks = query_all(
        "SELECT con.conname AS name, ref.relname AS ref_table, "
        "array_agg(att.attname ORDER BY k.ord) AS cols, array_agg(ratt.attname ORDER BY k.ord) AS ref_cols "
        "FROM pg_constraint AS con JOIN pg_class AS ref ON ref.oid = con.confrelid "
        "CROSS JOIN LATERAL unnest(con.conkey, con.confkey) WITH ORDINALITY AS k(attnum, refnum, ord) "
        "JOIN pg_attribute AS att ON att.attrelid = con.conrelid AND att.attnum = k.attnum "
        "JOIN pg_attribute AS ratt ON ratt.attrelid = con.confrelid AND ratt.attnum = k.refnum "
        "WHERE con.conrelid = %s::regclass AND con.contype = 'f' "
        "GROUP BY con.conname, ref.relname", (table,))
    checks = _check_rules(table)

    fk_columns = set()
    single_ref = {}
    for fk in fks:
        fk_columns.update(fk["cols"])
        if len(fk["cols"]) == 1:
            single_ref[fk["cols"][0]] = fk["ref_table"]

    columns = []
    for c in cols:
        name = c["name"]
        rules = [r for r in checks if re.search(r"\b%s\b" % re.escape(name), r["rule"])]
        column = {
            "name": name, "type": c["type"], "nullable": c["nullable"],
            "max_length": c["max_length"], "has_default": c["default_value"] is not None,
            "is_pk": name in pk,
            "auto": name in pk and c["type"] in INTEGER_TYPES and name not in fk_columns,
            "ref": single_ref.get(name), "choices": None, "min": None, "max": None,
            "rules": [r["rule"] for r in rules],
        }
        for r in rules:
            choices = _choices_from_rule(r["rule"], c["type"])
            if choices:
                column["choices"] = choices
            low = re.search(r"\b%s >= (-?\d+)" % re.escape(name), r["rule"])
            high = re.search(r"\b%s <= (-?\d+)" % re.escape(name), r["rule"])
            if low:
                column["min"] = int(low.group(1))
            if high:
                column["max"] = int(high.group(1))
        columns.append(column)

    return {"name": table, "label": label(table), "note": NOTES.get(table), "columns": columns,
            "pk": pk, "fks": fks, "rules": [r["rule"] for r in checks]}


def options(ref_table):
    """[(value, label)] of a referenced table for a drop-down list."""
    query = OPTION_SQL.get(ref_table)
    if query is None:
        info = describe(ref_table)
        if len(info["pk"]) != 1:
            return []
        key = sql.Identifier(info["pk"][0])
        query = sql.SQL("SELECT {k} AS value, {k}::text AS label FROM {t} ORDER BY {k}").format(
            k=key, t=sql.Identifier(ref_table))
    return [(r["value"], r["label"]) for r in query_all(query)]
