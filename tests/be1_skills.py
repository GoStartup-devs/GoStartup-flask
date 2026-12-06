"""BE-1 tests of the skills blueprint (contract section 8.5).

Run from the repository root:

    .venv/Scripts/python.exe tests/be1_skills.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from be1_common import (INT, OPT_INT, OPT_STR, Checker, check_keys, check_row_keys,  # noqa: E402
                        dev_sql, get_page, login_as, make_app)

ck = Checker("be1_skills")
app = make_app()

ROW_KEYS = {"skill_id": INT, "skill_name": str, "category": str, "parent_skill_id": OPT_INT,
            "parent_skill_name": OPT_STR, "depth": INT, "path": str, "num_students": INT,
            "avg_proficiency": (float, type(None)), "num_open_projects": INT}


def test_catalog():
    ck.section("GET /skills")
    resp, tpl, ctx = get_page(app, app.test_client(), "/skills")
    ck.check(resp.status_code == 200 and tpl == "skills/catalog.html", "visitor 200 catalog.html",
             (resp.status_code, tpl))
    check_keys(ck, ctx, {"categories": list, "totals": dict}, "catalog")

    categories = ctx["categories"]
    names = [c["category"] for c in categories]
    from helpers import dev_sql as ordered_sql  # expected order from PostgreSQL (collation differs by OS)
    expected = [r["category"] for r in ordered_sql("SELECT DISTINCT category FROM skill ORDER BY category")]
    ck.check(names == expected, "categories A-Z", names)
    ck.check(len(names) == len(set(names)), "each category once")
    rows = []
    for c in categories:
        ck.check(set(c) == {"category", "skills"} and isinstance(c["skills"], list) and c["skills"],
                 "category dict", c.get("category"))
        for s in c["skills"]:
            check_row_keys(ck, s, ROW_KEYS, "catalog skill")
            ck.check(s["category"] == c["category"], "skill listed in its own category",
                     (s["skill_name"], s["category"], c["category"]))
            rows.append(s)

    db_skills = dev_sql("SELECT sk.skill_id, sk.skill_name, sk.category, sk.parent_skill_id, "
                        "p.skill_name AS parent_skill_name FROM skill AS sk "
                        "LEFT JOIN skill AS p ON p.skill_id = sk.parent_skill_id")
    by_id = {s["skill_id"]: s for s in rows}
    ck.check(len(rows) == len(db_skills) == 40, "all 40 skills", len(rows))
    ck.check(len(by_id) == len(rows), "each skill exactly once")
    for d in db_skills:
        s = by_id.get(d["skill_id"])
        if not ck.check(s is not None, f"skill {d['skill_name']} present"):
            continue
        ck.check((s["skill_name"], s["category"], s["parent_skill_id"], s["parent_skill_name"]) ==
                 (d["skill_name"], d["category"], d["parent_skill_id"], d["parent_skill_name"]),
                 f"{d['skill_name']} columns")
        if s["parent_skill_id"] is None:
            ck.check(s["depth"] == 0 and s["path"] == s["skill_name"], f"root {s['skill_name']}")
        else:
            parent = by_id[s["parent_skill_id"]]
            ck.check(s["depth"] == parent["depth"] + 1, f"depth of {s['skill_name']}")
            ck.check(s["path"] == parent["path"] + " > " + s["skill_name"],
                     f"path of {s['skill_name']}", s["path"])

    nlp = [s for s in rows if s["skill_name"] == "Natural Language Processing"][0]
    ck.check(nlp["depth"] == 2 and nlp["path"] ==
             "Machine Learning > Deep Learning > Natural Language Processing", "NLP path", nlp)
    react = [s for s in rows if s["skill_name"] == "React"][0]
    ck.check(react["category"] == "Software Development" and react["path"] == "JavaScript > React",
             "React in its own category with its path", react)

    # inside a category a parent comes right before its sub-skills
    for c in categories:
        paths = [s["path"].split(" > ") for s in c["skills"]]
        ck.check(paths == sorted(paths), f"{c['category']} ordered by path", paths)

    # counts against the database
    stats = {r["skill_id"]: r for r in dev_sql(
        "SELECT sk.skill_id, "
        "(SELECT COUNT(*) FROM student_skill AS ss WHERE ss.skill_id = sk.skill_id) AS n, "
        "(SELECT ROUND(AVG(proficiency), 1)::float FROM student_skill AS ss "
        " WHERE ss.skill_id = sk.skill_id) AS avg, "
        "(SELECT COUNT(*) FROM project_requirement AS pr JOIN project AS p "
        " ON p.project_id = pr.project_id WHERE pr.skill_id = sk.skill_id "
        " AND p.status = 'open') AS open "
        "FROM skill AS sk")}
    for s in rows:
        d = stats[s["skill_id"]]
        ck.check((s["num_students"], s["avg_proficiency"], s["num_open_projects"]) ==
                 (d["n"], d["avg"], d["open"]), f"counts of {s['skill_name']}")
    ck.check(all(s["avg_proficiency"] is None or round(s["avg_proficiency"], 1) ==
                 s["avg_proficiency"] for s in rows), "avg_proficiency has 1 decimal")

    totals = ctx["totals"]
    check_keys(ck, totals, {"skills": INT, "categories": INT, "root_skills": INT,
                            "sub_skills": INT}, "totals")
    ck.check(totals == {"skills": 40, "categories": len(categories), "root_skills": 31,
                        "sub_skills": 9}, "totals", totals)
    ck.check(totals["categories"] == 11, "11 categories")

    client = app.test_client()
    login_as(client, "student", 168)
    resp, tpl, ctx2 = get_page(app, client, "/skills")
    ck.check(resp.status_code == 200 and ctx2["totals"] == totals, "student sees the same catalog")
    client = app.test_client()
    login_as(client, "faculty", 1)
    resp = client.get("/skills")
    ck.check(resp.status_code == 200, "faculty 200")


def main():
    ck.run(test_catalog)
    return ck.summary()


if __name__ == "__main__":
    sys.exit(main())
