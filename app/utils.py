"""Small helpers shared by all blueprints (parsing, pagination, redirects)."""
import math
from datetime import date

from flask import redirect, request, url_for

PROFICIENCY_LABELS = {1: "Beginner", 2: "Elementary", 3: "Intermediate",
                      4: "Advanced", 5: "Expert"}

AUI_DOMAIN = "@aui.ma"


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def parse_int(value, default=None, min_value=None, max_value=None):
    """int(value) or ``default`` when missing/invalid/out of range."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    if min_value is not None and number < min_value:
        return default
    if max_value is not None and number > max_value:
        return default
    return number


def parse_date(value):
    """'YYYY-MM-DD' -> datetime.date, or None when missing/invalid."""
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def clean_text(value):
    """Strip whitespace; '' when missing. Does not truncate: validate length
    separately so the user gets an error instead of silent truncation."""
    return (value or "").strip()


def normalize_email(value):
    return (value or "").strip().lower()


def is_aui_email(email):
    """Mirrors the CHECK constraint ``email LIKE '%_@aui.ma'`` plus basic
    sanity (one '@', no spaces, at most 50 characters)."""
    return (bool(email)
            and len(email) <= 50
            and email.endswith(AUI_DOMAIN)
            and len(email) > len(AUI_DOMAIN)
            and email.count("@") == 1
            and " " not in email)


def get_page():
    """Current page number from ?page= (>= 1)."""
    return parse_int(request.args.get("page"), default=1, min_value=1)


def clean_params(**kwargs):
    """Drop None / '' / False values: builds the ``params`` dict passed to the
    pagination macro so page links keep the active filters."""
    return {k: v for k, v in kwargs.items() if v not in (None, "", False)}


# --------------------------------------------------------------------------
# Pagination
# --------------------------------------------------------------------------

def paginate(total, page, per_page):
    """Pagination dict used by every paginated page.

    Example: paginate(144, 2, 12) ->
        {"page": 2, "per_page": 12, "total": 144, "pages": 12,
         "offset": 12, "has_prev": True, "has_next": True,
         "prev_page": 1, "next_page": 3}
    ``page`` is clamped to [1, pages]; pages is at least 1.
    """
    total = int(total or 0)
    pages = max(1, math.ceil(total / per_page)) if per_page else 1
    page = min(max(1, int(page or 1)), pages)
    return {
        "page": page,
        "per_page": per_page,
        "total": total,
        "pages": pages,
        "offset": (page - 1) * per_page,
        "has_prev": page > 1,
        "has_next": page < pages,
        "prev_page": page - 1 if page > 1 else None,
        "next_page": page + 1 if page < pages else None,
    }


# --------------------------------------------------------------------------
# Redirects
# --------------------------------------------------------------------------

def is_safe_url(target):
    """Only allow relative, same-site paths such as '/projects/3'."""
    return (bool(target) and target.startswith("/") and not target.startswith("//")
            and "\\" not in target and "://" not in target)


def redirect_next(default_endpoint, **values):
    """Redirect to the ``next`` form/query field if it is a safe relative URL,
    otherwise to url_for(default_endpoint, **values)."""
    target = request.form.get("next") or request.args.get("next")
    if is_safe_url(target):
        return redirect(target)
    return redirect(url_for(default_endpoint, **values))
