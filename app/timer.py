"""Exam clock with compensatory time.

allowed time = base minutes + COMPENSATORY_MIN_PER_HOUR (default 20) per hour of
base time, rounded up. The 20 min/hour figure follows the Indian Government
written-examination guidelines for persons with benchmark disabilities issued
under the RPwD Act 2016 (DEPwD / MoSJE, 2018; confirm the current circular for
your exam body). Eligibility is decided by the exam body, so the candidate cannot
change base time or the rate: both come from the paper file or the environment
(EXAM_BASE_MINUTES, COMPENSATORY_MIN_PER_HOUR; 0 disables the extra time).

The deadline is enforced server-side on every request: at zero the session is
locked and flagged auto_submitted. Spoken/visible warnings fire at 15, 5 and 1
minutes remaining.
"""
import math
import os
from datetime import datetime, timezone

WARN_MINUTES = (15, 5, 1)
DEFAULT_BASE_MINUTES = 60


def clock():
    """Current UTC time. Tests patch this."""
    return datetime.now(timezone.utc)


def _utc(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def base_minutes(paper=None):
    v = (paper or {}).get("duration_minutes") or os.getenv("EXAM_BASE_MINUTES")
    try:
        v = int(v)
    except (TypeError, ValueError):
        return DEFAULT_BASE_MINUTES
    return v if 1 <= v <= 1440 else DEFAULT_BASE_MINUTES


def extra_minutes(base, paper=None):
    if (paper or {}).get("compensatory") is False:
        return 0
    try:
        rate = float(os.getenv("COMPENSATORY_MIN_PER_HOUR", "20"))
    except ValueError:
        rate = 20.0
    return max(0, math.ceil(base * rate / 60))


def allowed_seconds(paper=None):
    b = base_minutes(paper)
    return (b + extra_minutes(b, paper)) * 60


def remaining(s):
    left = s.allowed_seconds - (clock() - _utc(s.created_at)).total_seconds()
    return max(0, int(math.ceil(left)))


def _warned(s):
    return {int(x) for x in (s.warned or "").split(",") if x}


def due_warning(s, mark=True):
    """Minutes of the lowest threshold newly crossed (e.g. 5), or None.

    All crossed thresholds are marked so a late resume says one warning, not three."""
    left, done = remaining(s), _warned(s)
    crossed = [m for m in WARN_MINUTES if left <= m * 60 < s.allowed_seconds and m not in done]
    if not crossed:
        return None
    if mark:
        s.warned = ",".join(str(m) for m in sorted(done | set(crossed)))
    return min(crossed)


def enforce(db, s):
    """Auto-submit when time is up. Returns True if the session was just closed."""
    if not s.locked and remaining(s) <= 0:
        s.locked, s.auto_submitted = True, True
        s.reviewing, s.pending_answer_id, s.dictating_answer_id = False, None, None
        s.submitted_at = clock()
        db.add(s); db.commit(); db.refresh(s)
        return True
    return False


def view(s, announce=False):
    """Timer block for API responses. announce=True also consumes a due warning."""
    w = due_warning(s, mark=announce)
    return {"allowed_seconds": s.allowed_seconds, "remaining_seconds": remaining(s),
            "warning": w, "auto_submitted": s.auto_submitted,
            "speak": (f"{w} minute{'s' if w != 1 else ''} remaining." if w else None)}
