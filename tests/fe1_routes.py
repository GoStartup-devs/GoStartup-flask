"""FE-1 end-to-end check through the real routes (Flask test client, gostartup_dev).

Run from the repository root:

    .venv/Scripts/python.exe tests/fe1_routes.py [output_dir]

1. GET pages: every FE-1 page (and the FE-2 pages, for base.html) as visitor,
   student 168, project owner 821 and faculty 1 -> expected status, expected
   template, no undefined values printed, and the HTML checks of fe1_render.py.
2. POST forms: CSRF is ENABLED. Each form is parsed out of the rendered page and
   submitted with the values a browser would send (hidden csrf_token included):
   register, profile info, add / update / remove skill, add / remove interest,
   mark read, mark all read, faculty endorsement, sign out, sign in (form, ?next=
   and demo-account buttons), directory filters and pagination links.
   Rows are only written through the app's own POST routes, all on a throwaway
   student "test.fe1.<n>@aui.ma"; everything is deleted at the end.
Rendered HTML is written outside the repository for inspection.
"""
import os
import re
import sys
import tempfile
import time
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from helpers import captured_templates, dev_sql, login_as, make_app  # noqa: E402
from fe1_render import UNDEFINED_SEEN, Checker, RecordingUndefined  # noqa: E402

FE1_TEMPLATES = {"index.html", "auth/login.html", "auth/register.html", "students/profile.html",
                 "students/directory.html", "students/view.html", "notifications/list.html",
                 "skills/catalog.html", "errors/error.html"}

OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    tempfile.gettempdir(), "gostartup_fe1_routes"))
FAILURES = []
COUNT = {"ok": 0}


def fail(msg):
    FAILURES.append(msg)
    print("  FAIL", msg)


def ok(msg):
    COUNT["ok"] += 1
    print("  ok  ", msg)


# --------------------------------------------------------------------------
# Form parsing: what a browser would submit
# --------------------------------------------------------------------------

class FormParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms = []
        self.form = None
        self.select = None
        self.textarea = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.form = {"action": a.get("action", ""), "method": a.get("method", "get").lower(),
                         "attrs": a, "fields": [], "buttons": []}
            self.forms.append(self.form)
        elif self.form is None:
            return
        elif tag == "input":
            self.form["fields"].append({"tag": "input", "name": a.get("name"), "type": a.get("type", "text"),
                                        "value": a.get("value", ""), "checked": "checked" in a, "attrs": a})
        elif tag == "select":
            self.select = {"tag": "select", "name": a.get("name"), "options": [], "attrs": a}
            self.form["fields"].append(self.select)
        elif tag == "option" and self.select is not None:
            self.select["options"].append({"value": a.get("value", ""), "selected": "selected" in a})
        elif tag == "textarea":
            self.textarea = {"tag": "textarea", "name": a.get("name"), "value": "", "attrs": a}
            self.form["fields"].append(self.textarea)
        elif tag == "button":
            self.form["buttons"].append(a)

    def handle_endtag(self, tag):
        if tag == "form":
            self.form = None
        elif tag == "select":
            self.select = None
        elif tag == "textarea":
            self.textarea = None

    def handle_data(self, data):
        if self.textarea is not None:
            self.textarea["value"] += data


def forms_of(html):
    p = FormParser()
    p.feed(html)
    return p.forms


def form_data(form):
    """Successful controls of the form, as a browser sends them."""
    data = []
    for f in form["fields"]:
        name = f.get("name")
        if not name:
            continue
        if f["tag"] == "input":
            if f["type"] in ("submit", "button", "reset", "image"):
                continue
            if f["type"] in ("checkbox", "radio") and not f["checked"]:
                continue
            data.append((name, f["value"]))
        elif f["tag"] == "select":
            opts = f["options"]
            chosen = next((o for o in opts if o["selected"]), opts[0] if opts else None)
            if chosen is not None:
                data.append((name, chosen["value"]))
        else:
            data.append((name, f["value"]))
    return data


def find_form(html, action, predicate=None):
    for form in forms_of(html):
        if form["action"] == action and (predicate is None or predicate(form)):
            return form
    return None


def submit(client, form, **overrides):
    data = dict(form_data(form))
    data.update({k: str(v) for k, v in overrides.items()})
    if form["method"] == "post":
        if "csrf_token" not in data:
            fail(f"form {form['action']} has no csrf_token")
        return client.post(form["action"], data=data)
    return client.get(form["action"], query_string=data)


def location(resp):
    loc = resp.headers.get("Location", "")
    u = urlparse(loc)
    return u.path + (("?" + u.query) if u.query else "") + (("#" + u.fragment) if u.fragment else "")


# --------------------------------------------------------------------------
# GET helper
# --------------------------------------------------------------------------

def get(app, client, url, status=200, template=None, label="", redirect_to=None):
    UNDEFINED_SEEN.clear()
    with captured_templates(app) as rendered:
        resp = client.get(url)
    name = f"{label} GET {url}"
    if resp.status_code != status:
        fail(f"{name}: status {resp.status_code}, expected {status}")
        return resp, ""
    if redirect_to is not None:
        if not location(resp).startswith(redirect_to):
            fail(f"{name}: redirected to {location(resp)}, expected {redirect_to}")
        else:
            ok(f"{name} -> {resp.status_code} {location(resp)}")
        return resp, ""
    html = resp.get_data(as_text=True)
    names = [n for n, _ in rendered]
    problems = []
    if template and template not in names:
        problems.append(f"template {names}, expected {template}")
    if UNDEFINED_SEEN:
        problems.append(f"undefined printed: {sorted(set(UNDEFINED_SEEN))}")
    if names and names[0] in FE1_TEMPLATES:
        c = Checker()
        c.feed(html)
        problems += c.finish()
    else:
        # FE-2 page: only the base.html parts are FE-1's
        if 'class="app-band navbar' not in html or "/static/js/app.js" not in html:
            problems.append("base.html navbar/scripts missing")
    safe = re.sub(r"[^\w]+", "_", f"{label}_{url}").strip("_")[:80]
    with open(os.path.join(OUT, safe + ".html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    if problems:
        fail(f"{name} [{', '.join(names)}]: " + "; ".join(problems))
    else:
        ok(f"{name} -> {resp.status_code} {names[0] if names else ''}")
    return resp, html


def flashes(html):
    return [unescape(m) for m in re.findall(r'<div class="alert-message">(.*?)</div>', html, re.S)]


def expect_flash(html, pattern, label):
    msgs = flashes(html)
    if any(re.search(pattern, m) for m in msgs):
        ok(f"{label}: flash {next(m for m in msgs if re.search(pattern, m))!r}")
    else:
        fail(f"{label}: expected flash /{pattern}/, got {msgs}")


# --------------------------------------------------------------------------
# 1. GET pages per role
# --------------------------------------------------------------------------

def get_pages(app):
    print("\nGET pages")
    c = app.test_client()
    print(" visitor")
    get(app, c, "/", template="index.html", label="visitor")
    get(app, c, "/login", template="auth/login.html", label="visitor")
    get(app, c, "/login?next=/profile", template="auth/login.html", label="visitor")
    get(app, c, "/register", template="auth/register.html", label="visitor")
    get(app, c, "/skills", template="skills/catalog.html", label="visitor")
    get(app, c, "/projects", template="projects/list.html", label="visitor")
    get(app, c, "/projects/3", template="projects/detail.html", label="visitor")
    get(app, c, "/insights", template="insights/index.html", label="visitor")
    get(app, c, "/students", status=302, label="visitor", redirect_to="/login?next=/students")
    get(app, c, "/profile", status=302, label="visitor", redirect_to="/login?next=/profile")
    get(app, c, "/notifications", status=302, label="visitor", redirect_to="/login")
    get(app, c, "/no-such-page", status=404, template="errors/error.html", label="visitor")
    get(app, c, "/students/1/endorse", status=405, template="errors/error.html", label="visitor")
    r = c.get("/api/notifications/unread-count")
    if r.status_code == 200 and r.get_json() == {"unread": 0}:
        ok("visitor GET /api/notifications/unread-count -> {'unread': 0}")
    else:
        fail(f"visitor unread-count: {r.status_code} {r.get_data(as_text=True)[:80]}")

    for label, kind, uid in (("student168", "student", 168), ("owner821", "student", 821)):
        print(f" {label}")
        c = app.test_client()
        login_as(c, kind, uid)
        get(app, c, "/", status=302, label=label, redirect_to="/dashboard")
        get(app, c, "/dashboard", template="dashboard.html", label=label)
        get(app, c, "/profile", template="students/profile.html", label=label)
        get(app, c, "/students", template="students/directory.html", label=label)
        get(app, c, "/students?q=silva", template="students/directory.html", label=label)
        get(app, c, "/students?skill_id=3&min_proficiency=4", template="students/directory.html", label=label)
        get(app, c, "/students?page=3", template="students/directory.html", label=label)
        get(app, c, "/students?q=zzzzqqq", template="students/directory.html", label=label)
        get(app, c, f"/students/{uid}", template="students/view.html", label=label)
        get(app, c, "/students/1", template="students/view.html", label=label)
        get(app, c, "/students/999999", status=404, template="errors/error.html", label=label)
        get(app, c, "/notifications", template="notifications/list.html", label=label)
        get(app, c, "/notifications?filter=unread", template="notifications/list.html", label=label)
        get(app, c, "/notifications?page=2", template="notifications/list.html", label=label)
        get(app, c, "/skills", template="skills/catalog.html", label=label)
        get(app, c, "/projects", template="projects/list.html", label=label)
        get(app, c, "/applications", template="applications/mine.html", label=label)
        get(app, c, "/login", status=302, label=label, redirect_to="/dashboard")
        r = c.get("/api/notifications/unread-count")
        data = r.get_json() or {}
        if r.status_code == 200 and isinstance(data.get("unread"), int):
            ok(f"{label} unread-count JSON {data}")
        else:
            fail(f"{label} unread-count: {r.status_code} {data}")
    get(app, c, "/projects/3/manage", template="projects/manage.html", label="owner821")

    print(" faculty1")
    c = app.test_client()
    login_as(c, "faculty", 1)
    get(app, c, "/dashboard", template="dashboard_faculty.html", label="faculty1")
    get(app, c, "/students", template="students/directory.html", label="faculty1")
    get(app, c, "/students?skill_id=3&min_proficiency=3", template="students/directory.html", label="faculty1")
    get(app, c, "/students/168", template="students/view.html", label="faculty1")
    get(app, c, "/students/821", template="students/view.html", label="faculty1")
    get(app, c, "/skills", template="skills/catalog.html", label="faculty1")
    get(app, c, "/profile", status=403, template="errors/error.html", label="faculty1")
    get(app, c, "/notifications", status=403, template="errors/error.html", label="faculty1")
    get(app, c, "/projects/new", status=403, template="errors/error.html", label="faculty1")


# --------------------------------------------------------------------------
# 2. POST forms (CSRF enabled), all writes on a throwaway student
# --------------------------------------------------------------------------

def post_flows(app):
    print("\nPOST forms (CSRF enabled)")
    email = f"test.fe1.{int(time.time())}@aui.ma"
    c = app.test_client()

    # --- register: invalid then valid ---
    _, html = get(app, c, "/register", template="auth/register.html", label="register")
    form = find_form(html, "/register")
    r = submit(c, form, first_name="", last_name="FeOne", email="someone@gmail.com", birth_date="2004-05-06")
    page = r.get_data(as_text=True)
    if r.status_code == 200 and "First name is required." in page and "Use your AUI email address" in page \
            and 'value="FeOne"' in page and "has-error" in page:
        ok("register invalid -> 200 with field errors and kept values")
    else:
        fail(f"register invalid -> {r.status_code}")
    form = find_form(page, "/register")
    r = submit(c, form, first_name="Test", last_name="FeOne", email=email, birth_date="2004-05-06")
    if r.status_code == 302 and location(r).startswith("/profile"):
        ok(f"register valid -> 302 {location(r)}")
    else:
        fail(f"register valid -> {r.status_code} {location(r)}")
        return email
    sid = dev_sql("SELECT student_id FROM student WHERE email = %s", (email,))[0]["student_id"]
    _, html = get(app, c, "/profile", template="students/profile.html", label="new student")
    expect_flash(html, r"Welcome to GoStartup, Test!", "register")
    if "You have not added any skills yet" in html:
        ok("empty skills state shown")
    else:
        fail("empty skills state missing")

    # --- personal information ---
    form = find_form(html, "/profile/info")
    r = submit(c, form, first_name="Testy")
    _, html = get(app, c, "/profile", template="students/profile.html", label="after info")
    expect_flash(html, r"Your information was updated\.", "update_info")
    if '<p class="profile-head__name">Testy FeOne</p>' in html and "<strong>Testy FeOne</strong>" in html:
        ok("new name shown in the profile band and the nav drawer")
    else:
        fail("updated name not shown")

    # --- add a skill (may trigger match notifications) ---
    form = find_form(html, "/profile/skills", lambda f: any(x.get("name") == "skill_id" and x["tag"] == "select"
                                                             for x in f["fields"]))
    r = submit(c, form, skill_id=3, proficiency=4)
    if r.status_code == 302 and location(r) == "/profile#skills":
        ok("add skill -> 302 /profile#skills")
    else:
        fail(f"add skill -> {r.status_code} {location(r)}")
    _, html = get(app, c, "/profile", template="students/profile.html", label="after add skill")
    expect_flash(html, r"Skill added: SQL Databases \(Advanced\)\.", "save_skill insert")
    if 'aria-label="Level 4 of 5: Advanced"' in html:
        ok("proficiency meter shows level 4")
    else:
        fail("proficiency meter for the new skill missing")

    # --- change level with the per-row (autosubmit) form ---
    form = find_form(html, "/profile/skills", lambda f: ("skill_id", "3") in form_data(f)
                     and any("data-autosubmit" in x.get("attrs", {}) for x in f["fields"]))
    if form is None:
        fail("per-row level form with data-autosubmit not found")
    else:
        submit(c, form, proficiency=5)
        _, html = get(app, c, "/profile", template="students/profile.html", label="after level change")
        expect_flash(html, r"Skill updated: SQL Databases is now Expert\.", "save_skill update")

    # --- interests ---
    form = find_form(html, "/profile/interests")
    submit(c, form, interest="Robotics FE1")
    _, html = get(app, c, "/profile", template="students/profile.html", label="after add interest")
    expect_flash(html, r"Interest added: Robotics FE1\.", "add_interest")
    form = find_form(html, "/profile/interests", None)
    submit(c, form, interest="robotics fe1")
    _, html = get(app, c, "/profile", template="students/profile.html", label="duplicate interest")
    expect_flash(html, r"You already listed this interest\.", "add_interest duplicate")
    form = find_form(html, "/profile/interests/delete", lambda f: ("interest", "Robotics FE1") in form_data(f))
    if form is None:
        fail("remove-interest chip form not found")
    else:
        submit(c, form)
        _, html = get(app, c, "/profile", template="students/profile.html", label="after remove interest")
        expect_flash(html, r"Interest removed\.", "delete_interest")

    # --- notifications: mark read (with next), mark all read ---
    unread = dev_sql("SELECT COUNT(*) AS n FROM notification WHERE student_id = %s AND is_read = 0", (sid,))[0]["n"]
    r = c.get("/api/notifications/unread-count")
    if r.get_json() == {"unread": unread}:
        ok(f"unread-count API matches database ({unread})")
    else:
        fail(f"unread-count API {r.get_json()} vs database {unread}")
    _, html = get(app, c, "/notifications", template="notifications/list.html", label="new student")
    shown = "9+" if unread > 9 else str(unread)
    badge = re.search(r'<span id="nav-unread-badge" class="badge-count( is-hidden)?"[^>]*>([^<]*)</span>', html)
    if badge and bool(badge.group(1)) == (unread == 0) and badge.group(2) == shown:
        ok(f"band badge matches unread count ({shown}{', hidden' if not unread else ''})")
    else:
        fail("navbar badge state wrong")
    if unread:
        form = next((f for f in forms_of(html) if re.fullmatch(r"/notifications/\d+/read", f["action"])), None)
        nxt = dict(form_data(form)).get("next")
        r = submit(c, form)
        if r.status_code == 302 and location(r) == nxt:
            ok(f"mark_read -> 302 {nxt}")
        else:
            fail(f"mark_read -> {r.status_code} {location(r)} (next {nxt})")
        _, html = get(app, c, "/notifications", template="notifications/list.html", label="after mark read")
        form = find_form(html, "/notifications/read-all")
        if unread > 1:
            if form is None:
                fail("mark-all form missing while unread > 0")
            else:
                submit(c, form)
                _, html = get(app, c, "/notifications", template="notifications/list.html", label="after mark all")
                expect_flash(html, r"notifications? marked as read\.", "mark_all_read")
        if find_form(html, "/notifications/read-all") is None and "You are all caught up" in html:
            ok("no mark-all button and caught-up subtitle when nothing is unread")
        else:
            fail("mark-all button still shown after reading everything")
    else:
        print("  (the new skill matched no open project: mark-read flow skipped)")

    # --- sign out from the navbar ---
    form = find_form(html, "/logout")
    r = submit(c, form)
    if r.status_code == 302 and location(r) == "/":
        ok("sign out -> 302 /")
    else:
        fail(f"sign out -> {r.status_code} {location(r)}")
    _, html = get(app, c, "/", template="index.html", label="after sign out")
    expect_flash(html, r"You have been signed out\.", "logout")

    # --- faculty signs in with the form (kind = faculty) and endorses ---
    _, html = get(app, c, "/login", template="auth/login.html", label="faculty login")
    form = find_form(html, "/login", lambda f: any(x.get("attrs", {}).get("id") == "email" for x in f["fields"]))
    r = c.post("/login", data=dict(form_data(form), email="amara.okafor@aui.ma", kind="faculty"))
    if r.status_code == 302 and location(r) == "/dashboard":
        ok("faculty sign in -> 302 /dashboard")
    else:
        fail(f"faculty sign in -> {r.status_code} {location(r)}")
    _, html = get(app, c, f"/students/{sid}", template="students/view.html", label="faculty view")
    form = find_form(html, f"/students/{sid}/endorse")
    if form is None:
        fail("endorse form missing for faculty")
    else:
        submit(c, form, skill_id=3)
        _, html = get(app, c, f"/students/{sid}", template="students/view.html", label="after endorse")
        expect_flash(html, r"You endorsed Testy FeOne's SQL Databases skill\.", "endorse")
        if "Endorsed by you" in html and "You have endorsed every skill Testy lists." in html:
            ok("endorsed mark and 'endorsed every skill' message shown")
        else:
            fail("endorsed-by-you state not shown")
    form = find_form(html, "/logout")
    submit(c, form)

    # --- visitor -> protected page -> login with ?next= -> back to the page ---
    r = c.get("/profile")
    _, html = get(app, c, location(r), template="auth/login.html", label="login next")
    expect_flash(html, r"Please sign in to continue\.", "login_required")
    form = find_form(html, "/login", lambda f: any(x.get("attrs", {}).get("id") == "email" for x in f["fields"]))
    if dict(form_data(form)).get("next") != "/profile":
        fail(f"hidden next is {dict(form_data(form)).get('next')!r}, expected '/profile'")
    r = submit(c, form, email="nobody.fe1@aui.ma")
    page = r.get_data(as_text=True)
    if r.status_code == 200 and "No account found for this email address." in page and 'href="/register"' in page:
        ok("unknown email -> 200 with error and register link")
    else:
        fail(f"unknown email -> {r.status_code}")
    form = find_form(page, "/login", lambda f: any(x.get("attrs", {}).get("id") == "email" for x in f["fields"]))
    r = submit(c, form, email=email)
    if r.status_code == 302 and location(r) == "/profile":
        ok("sign in with next -> 302 /profile")
    else:
        fail(f"sign in with next -> {r.status_code} {location(r)}")
    _, html = get(app, c, "/profile", template="students/profile.html", label="back as student")
    if "Dr. Amara Okafor" in html and "endorsed your" in html:
        ok("endorsement received listed on profile")
    else:
        fail("endorsement not listed on profile")
    _, html = get(app, c, "/notifications", template="notifications/list.html", label="endorse notif")
    if "Dr. Amara Okafor endorsed your SQL Databases skill." in html:
        ok("system notification from the endorsement trigger is listed")
    else:
        fail("endorsement notification not listed")

    # --- remove the skill (confirm attribute present) ---
    _, html = get(app, c, "/profile", template="students/profile.html", label="before remove")
    form = find_form(html, "/profile/skills/3/delete")
    if form is None or "data-confirm" not in form["attrs"]:
        fail("remove-skill form with data-confirm not found")
    else:
        submit(c, form)
        _, html = get(app, c, "/profile", template="students/profile.html", label="after remove skill")
        expect_flash(html, r"Skill removed: SQL Databases\.", "delete_skill")

    # --- demo-account button (no write) ---
    submit(c, find_form(html, "/logout"))
    _, html = get(app, c, "/login", template="auth/login.html", label="demo")
    form = find_form(html, "/login", lambda f: ("email", "leo.silva@aui.ma") in form_data(f))
    if form is None:
        fail("demo account button for Leo Silva not found")
    else:
        r = submit(c, form)
        if r.status_code == 302 and location(r) == "/dashboard":
            ok("demo account button -> 302 /dashboard")
        else:
            fail(f"demo account button -> {r.status_code} {location(r)}")

    # --- directory filter form and pagination links (GET) ---
    _, html = get(app, c, "/students", template="students/directory.html", label="directory")
    form = find_form(html, "/students")
    r = submit(c, form, q="", skill_id=3, min_proficiency=4)
    page = r.get_data(as_text=True)
    if r.status_code == 200 and "at level 4 or higher" in page:
        ok("directory filter form -> 200 with skill filter summary")
    else:
        fail(f"directory filter form -> {r.status_code}")
    nxt = re.search(r'<a class="page-link page-next" href="([^"]+)"', page)
    if nxt:
        href = nxt.group(1).replace("&amp;", "&")
        _, html2 = get(app, c, href, template="students/directory.html", label="pagination next")
        if "skill_id=3" in href and "min_proficiency=4" in href and "page=2" in href:
            ok(f"pagination keeps filters: {href}")
        else:
            fail(f"pagination link lost filters: {href}")
    return email


def cleanup(email):
    ids = [r["student_id"] for r in dev_sql(
        "SELECT student_id FROM student WHERE email LIKE 'test.fe1.%%@aui.ma'")]
    for sid in ids:
        dev_sql("DELETE FROM notification WHERE student_id = %s", (sid,))
        dev_sql("DELETE FROM endorsement WHERE student_id = %s", (sid,))
        dev_sql("DELETE FROM student_skill WHERE student_id = %s", (sid,))
        dev_sql("DELETE FROM student_interest WHERE student_id = %s", (sid,))
        dev_sql("DELETE FROM application WHERE student_id = %s", (sid,))
        dev_sql("DELETE FROM membership WHERE student_id = %s", (sid,))
        dev_sql("DELETE FROM student WHERE student_id = %s", (sid,))
    left = dev_sql("SELECT COUNT(*) AS n FROM student WHERE email LIKE 'test.fe1.%%@aui.ma'")[0]["n"]
    print(f"\nCleanup: removed test student(s) {ids}; remaining test rows: {left}")
    if left:
        fail("cleanup left test students behind")


def main():
    os.makedirs(OUT, exist_ok=True)
    app = make_app()
    app.jinja_env.undefined = RecordingUndefined
    get_pages(app)

    app_csrf = make_app(CSRF_ENABLED=True)
    app_csrf.jinja_env.undefined = RecordingUndefined
    email = None
    try:
        email = post_flows(app_csrf)
    finally:
        cleanup(email)

    print(f"\n{COUNT['ok']} checks passed, {len(FAILURES)} failed. HTML written to {OUT}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
