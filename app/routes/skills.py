"""skills blueprint: skill catalog (hierarchy via WITH RECURSIVE).

Owner: BE-1. Contract: docs/CONTRACT.md section 8.5.
"""
from itertools import groupby

from flask import Blueprint, render_template

from app.db import query_all

bp = Blueprint("skills", __name__)

# Roots are the skills without a parent (depth 0, path = name); every child is
# one level deeper and its path extends the parent's path. sort_path (an array
# of names) keeps each parent directly before its sub-skills whatever the
# collation does with the ' > ' separator.
CATALOG_SQL = """
WITH RECURSIVE skill_tree AS (
  SELECT sk.skill_id, sk.skill_name, sk.category, sk.parent_skill_id,
         0 AS depth,
         sk.skill_name::text AS path,
         ARRAY[sk.skill_name::text] AS sort_path
  FROM skill AS sk
  WHERE sk.parent_skill_id IS NULL
  UNION ALL
  SELECT c.skill_id, c.skill_name, c.category, c.parent_skill_id,
         st.depth + 1,
         st.path || ' > ' || c.skill_name,
         st.sort_path || c.skill_name::text
  FROM skill AS c
  JOIN skill_tree AS st ON c.parent_skill_id = st.skill_id
)
SELECT st.skill_id, st.skill_name, st.category, st.parent_skill_id,
       par.skill_name AS parent_skill_name, st.depth, st.path,
       (SELECT COUNT(*) FROM student_skill AS ss
        WHERE ss.skill_id = st.skill_id)::int AS num_students,
       (SELECT ROUND(AVG(ss.proficiency), 1) FROM student_skill AS ss
        WHERE ss.skill_id = st.skill_id)::float AS avg_proficiency,
       (SELECT COUNT(*) FROM project_requirement AS pr
        JOIN project AS p ON p.project_id = pr.project_id
        WHERE pr.skill_id = st.skill_id AND p.status = 'open')::int AS num_open_projects
FROM skill_tree AS st
LEFT OUTER JOIN skill AS par ON par.skill_id = st.parent_skill_id
ORDER BY st.category, st.sort_path
"""


@bp.route("/skills")
def catalog():
    """GET /skills - template skills/catalog.html. Contract 8.5.1."""
    rows = query_all(CATALOG_SQL)
    categories = [{"category": category, "skills": list(skills)}
                  for category, skills in groupby(rows, key=lambda r: r["category"])]
    root_skills = sum(1 for r in rows if r["depth"] == 0)
    totals = {"skills": len(rows),
              "categories": len(categories),
              "root_skills": root_skills,
              "sub_skills": len(rows) - root_skills}
    return render_template("skills/catalog.html", categories=categories, totals=totals)
