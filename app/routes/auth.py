"""auth blueprint: sign in with an AUI email, student registration, sign out.

Owner: BE-1. Contract: docs/CONTRACT.md section 8.2.

Prototype limitation: the schema has no password column, so signing in only
requires an existing AUI email address.
"""
from datetime import date

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from psycopg import errors

from app.db import error_message, execute, next_id, query_one, transaction
from app.security import login_user, logout_user
from app.utils import clean_text, is_aui_email, is_safe_url, normalize_email, parse_date

bp = Blueprint("auth", __name__)

MIN_BIRTH_DATE = date(1900, 1, 1)
MIN_AGE = 15
NAME_MAX = 30


# --------------------------------------------------------------------------
# Lookups and validation
# --------------------------------------------------------------------------

def _find_student(email):
    return query_one("SELECT s.student_id, s.first_name, s.last_name, s.email "
                     "FROM student AS s "
                     "WHERE LOWER(s.email) = %s", (email,))


def _find_faculty(email):
    return query_one("SELECT f.faculty_id, f.faculty_name, f.email "
                     "FROM faculty AS f "
                     "WHERE LOWER(f.email) = %s", (email,))


def _email_taken(email):
    """True when the email already belongs to a student or a faculty member."""
    row = query_one("SELECT (EXISTS (SELECT 1 FROM student AS s WHERE LOWER(s.email) = %s) "
                    "     OR EXISTS (SELECT 1 FROM faculty AS f WHERE LOWER(f.email) = %s)) "
                    "       AS taken", (email, email))
    return bool(row and row["taken"])


def _years_before(day, years):
    """The same calendar day ``years`` years earlier (Feb 29 -> Feb 28)."""
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def validate_person(form):
    """Check first_name, last_name and birth_date (registration and profile
    update). Returns (errors, birth_date) where errors maps field -> message,
    in form order."""
    errors_found = {}
    for field, label in (("first_name", "First name"), ("last_name", "Last name")):
        value = form.get(field, "")
        if not value:
            errors_found[field] = f"{label} is required."
        elif len(value) > NAME_MAX:
            errors_found[field] = f"{label} must be at most {NAME_MAX} characters."

    birth_date = parse_date(form.get("birth_date"))
    latest = _years_before(date.today(), MIN_AGE)
    if birth_date is None or birth_date < MIN_BIRTH_DATE or birth_date > latest:
        errors_found["birth_date"] = ("Enter a valid birth date "
                                      "(you must be at least 15 years old).")
        birth_date = None
    return errors_found, birth_date


def _email_error(email):
    """First error message for a login/registration email, or None."""
    if not email:
        return "Please enter your AUI email address."
    if not is_aui_email(email):
        return "Use your AUI email address (name@aui.ma)."
    return None


def _demo_accounts():
    """One-click demo accounts for the sign-in page (prototype convenience):
    student 168, the creator of the most open projects, the student with the
    most applications, faculty 1 and the faculty member who gave the most
    endorsements. Each account appears once."""
    accounts = []
    student_ids = []

    leo = query_one(
        "SELECT s.student_id, s.first_name || ' ' || s.last_name AS name, s.email, "
        "       (SELECT COUNT(*) FROM student_skill AS ss "
        "        WHERE ss.student_id = s.student_id) AS num_skills, "
        "       (SELECT COUNT(*) FROM endorsement AS e "
        "        WHERE e.student_id = s.student_id) AS num_endorsements "
        "FROM student AS s "
        "WHERE s.student_id = 168")
    if leo:
        note = f"{leo['num_skills']} skills"
        if leo["num_endorsements"]:
            note += ", endorsed by faculty"
        accounts.append({"kind": "student", "name": leo["name"], "email": leo["email"],
                         "note": note})
        student_ids.append(leo["student_id"])

    creator = query_one(
        "SELECT s.student_id, s.first_name || ' ' || s.last_name AS name, s.email, "
        "       COUNT(*) AS num_projects "
        "FROM project AS p "
        "JOIN student AS s ON s.student_id = p.creator_id "
        "WHERE p.status = 'open' AND NOT (s.student_id = ANY(%s)) "
        "GROUP BY s.student_id, s.first_name, s.last_name, s.email "
        "ORDER BY num_projects DESC, s.student_id "
        "LIMIT 1", (student_ids,))
    if creator:
        n = creator["num_projects"]
        accounts.append({"kind": "student", "name": creator["name"],
                         "email": creator["email"],
                         "note": f"Owner of {n} open project{'' if n == 1 else 's'}"})
        student_ids.append(creator["student_id"])

    applicant = query_one(
        "SELECT s.student_id, s.first_name || ' ' || s.last_name AS name, s.email, "
        "       COUNT(*) AS num_applications "
        "FROM application AS a "
        "JOIN student AS s ON s.student_id = a.student_id "
        "WHERE NOT (s.student_id = ANY(%s)) "
        "GROUP BY s.student_id, s.first_name, s.last_name, s.email "
        "ORDER BY num_applications DESC, s.student_id "
        "LIMIT 1", (student_ids,))
    if applicant:
        n = applicant["num_applications"]
        accounts.append({"kind": "student", "name": applicant["name"],
                         "email": applicant["email"],
                         "note": f"{n} application{'' if n == 1 else 's'} sent"})

    faculty_ids = []
    first = query_one("SELECT f.faculty_id, f.faculty_name, f.email, f.department "
                      "FROM faculty AS f "
                      "WHERE f.faculty_id = 1")
    if first:
        accounts.append({"kind": "faculty", "name": first["faculty_name"],
                         "email": first["email"], "note": first["department"]})
        faculty_ids.append(first["faculty_id"])

    endorser = query_one(
        "SELECT f.faculty_id, f.faculty_name, f.email, f.department, "
        "       COUNT(*) AS num_endorsements "
        "FROM endorsement AS e "
        "JOIN faculty AS f ON f.faculty_id = e.faculty_id "
        "WHERE NOT (f.faculty_id = ANY(%s)) "
        "GROUP BY f.faculty_id, f.faculty_name, f.email, f.department "
        "ORDER BY num_endorsements DESC, f.faculty_id "
        "LIMIT 1", (faculty_ids,))
    if endorser:
        n = endorser["num_endorsements"]
        accounts.append({"kind": "faculty", "name": endorser["faculty_name"],
                         "email": endorser["email"],
                         "note": f"{endorser['department']}, "
                                 f"{n} endorsement{'' if n == 1 else 's'} given"})
    return accounts


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------

@bp.route("/login", methods=["GET", "POST"])
def login():
    """GET/POST /login - template auth/login.html. Contract 8.2.1."""
    if g.get("user"):
        return redirect(url_for("main.dashboard"))

    source = request.form if request.method == "POST" else request.args
    next_url = clean_text(source.get("next"))
    form = {
        "email": normalize_email(request.form.get("email")) if request.method == "POST" else "",
        "kind": "faculty" if request.form.get("kind") == "faculty" else "student",
        "next": next_url if is_safe_url(next_url) else "",
    }
    errors_found = {}

    if request.method == "POST":
        email = form["email"]
        message = _email_error(email)
        if message:
            errors_found["email"] = message
        else:
            account = None
            if form["kind"] == "student":
                row = _find_student(email)
                if row:
                    account = ("student", row["student_id"],
                               row["first_name"] + " " + row["last_name"],
                               row["email"], row["first_name"])
            if account is None:
                row = _find_faculty(email)
                if row:
                    account = ("faculty", row["faculty_id"], row["faculty_name"],
                               row["email"], row["faculty_name"])
            if account is None:
                errors_found["email"] = "No account found for this email address."
            else:
                kind, user_id, name, account_email, greeting = account
                login_user(kind, user_id, name, account_email)
                flash(f"Welcome back, {greeting}!", "success")
                if form["next"]:
                    return redirect(form["next"])
                return redirect(url_for("main.dashboard"))

    return render_template("auth/login.html", form=form, errors=errors_found,
                           demo_accounts=_demo_accounts())


@bp.route("/register", methods=["GET", "POST"])
def register():
    """GET/POST /register - template auth/register.html. Contract 8.2.2."""
    if g.get("user"):
        return redirect(url_for("main.dashboard"))

    form = {"first_name": "", "last_name": "", "email": "", "birth_date": ""}
    errors_found = {}

    if request.method == "POST":
        form = {
            "first_name": clean_text(request.form.get("first_name")),
            "last_name": clean_text(request.form.get("last_name")),
            "email": normalize_email(request.form.get("email")),
            "birth_date": clean_text(request.form.get("birth_date")),
        }
        person_errors, birth_date = validate_person(form)
        errors_found.update({k: v for k, v in person_errors.items() if k != "birth_date"})
        message = _email_error(form["email"])
        if message is None and _email_taken(form["email"]):
            message = "An account with this email already exists."
        if message:
            errors_found["email"] = message
        if "birth_date" in person_errors:
            errors_found["birth_date"] = person_errors["birth_date"]

        if not errors_found:
            try:
                with transaction():
                    student_id = next_id("student", "student_id")
                    execute("INSERT INTO student (student_id, first_name, last_name, email, "
                            "                     birth_date) "
                            "VALUES (%s, %s, %s, %s, %s)",
                            (student_id, form["first_name"], form["last_name"],
                             form["email"], birth_date))
            except errors.UniqueViolation as exc:
                if exc.diag.constraint_name == "student_email_key":
                    errors_found["email"] = "An account with this email already exists."
                else:
                    flash("Your account could not be created, please try again.", "danger")
            except errors.IntegrityError as exc:
                flash(error_message(exc), "danger")
            else:
                login_user("student", student_id,
                           form["first_name"] + " " + form["last_name"], form["email"])
                flash(f"Welcome to GoStartup, {form['first_name']}! Add your skills so we "
                      f"can match you with projects.", "success")
                return redirect(url_for("students.profile"))

    return render_template("auth/register.html", form=form, errors=errors_found)


@bp.route("/logout", methods=["POST"])
def logout():
    """POST /logout - clears the session. Contract 8.2.3."""
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.index"))
