"""Jinja2 filters registered by create_app (see docs/CONTRACT.md section 7.3)."""
from datetime import date, datetime

from app.utils import PROFICIENCY_LABELS

DASH = "—"  # em dash shown for missing values


def _as_date(value):
    """datetime -> date; ISO string 'YYYY-MM-DD' -> date (defensive: dates
    coming out of json_agg are strings); '' -> None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        if not value.strip():
            return None
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return value
    return value


def fmt_date(value, style="medium"):
    """date -> text. Styles: 'medium' 'Dec 5, 2026' (default), 'short' 'Dec 5',
    'long' 'Saturday, December 5, 2026', 'iso' '2026-12-05'. None -> em dash."""
    value = _as_date(value)
    if value is None:
        return DASH
    if isinstance(value, str):
        return value
    if style == "iso":
        return value.isoformat()
    if style == "short":
        return f"{value:%b} {value.day}"
    if style == "long":
        return f"{value:%A}, {value:%B} {value.day}, {value.year}"
    return f"{value:%b} {value.day}, {value.year}"


def days_until(value):
    """Days from today to the date (negative when in the past); None -> None."""
    value = _as_date(value)
    if not isinstance(value, date):
        return None
    return (value - date.today()).days


def deadline_label(value):
    """'Due today', 'Due tomorrow', '12 days left', 'Closed yesterday',
    'Closed 3 days ago'."""
    days = days_until(value)
    if days is None:
        return DASH
    if days == 0:
        return "Due today"
    if days == 1:
        return "Due tomorrow"
    if days > 1:
        return f"{days} days left"
    if days == -1:
        return "Closed yesterday"
    return f"Closed {-days} days ago"


def ago(value):
    """Relative date for notifications: 'today', 'yesterday', '3 days ago',
    otherwise fmt_date (medium) for dates older than 30 days."""
    days = days_until(value)
    if days is None:
        return DASH
    if days >= 0:
        return "today" if days == 0 else fmt_date(value)
    if days == -1:
        return "yesterday"
    if days >= -30:
        return f"{-days} days ago"
    return fmt_date(value)


def plural(count, singular, plural_form=None):
    """{{ 3|plural('member') }} -> '3 members'; {{ 1|plural('match', 'matches') }}."""
    count = 0 if count is None else count
    word = singular if count == 1 else (plural_form or singular + "s")
    return f"{count} {word}"


def initials(name):
    """'Leo Silva' -> 'LS'; 'Dr. Amara Okafor' -> 'AO' (titles skipped)."""
    parts = [p for p in (name or "").replace(".", ". ").split()
             if p.lower().rstrip(".") not in ("dr", "prof", "mr", "mrs", "ms")]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][0].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def proficiency_label(level):
    """1..5 -> Beginner / Elementary / Intermediate / Advanced / Expert."""
    try:
        return PROFICIENCY_LABELS.get(int(level), DASH)
    except (TypeError, ValueError):
        return DASH


def age(birth_date):
    """Age in whole years from a birth date."""
    birth_date = _as_date(birth_date)
    if not isinstance(birth_date, date):
        return None
    today = date.today()
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day))


def register_filters(app):
    app.jinja_env.filters.update(
        fmt_date=fmt_date,
        days_until=days_until,
        deadline_label=deadline_label,
        ago=ago,
        plural=plural,
        initials=initials,
        proficiency_label=proficiency_label,
        age=age,
    )
