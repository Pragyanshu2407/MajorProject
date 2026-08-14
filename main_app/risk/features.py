"""Feature extraction for the student at-risk module.

build_student_features() is the only entry point other code should call. It
never raises on missing data -- a student with no attendance, no results, or
neither gets None/0 for the affected features plus an insufficient_data flag,
so a partially-onboarded or brand new student can't crash a prediction run.
"""
from datetime import timedelta

from . import config


def _total_pct(result):
    total = result.test1 + result.test2 + result.quiz + result.experiential + result.see
    return total / config.RESULT_TOTAL_MAX * 100


def _attendance_records(student):
    """(date, status) tuples for this student, oldest first."""
    from main_app.models import AttendanceReport

    return list(
        AttendanceReport.objects.filter(student=student)
        .select_related("attendance")
        .order_by("attendance__date")
        .values_list("attendance__date", "status")
    )


def _attendance_features(student):
    records = _attendance_records(student)
    total = len(records)

    attendance_pct = round(sum(1 for _, s in records if s) / total * 100, 1) if total else None

    attendance_trend = None
    if total >= config.MIN_TREND_RECORDS:
        last_date = records[-1][0]
        recent_cutoff = last_date - timedelta(days=config.TREND_WINDOW_DAYS)
        prior_cutoff = recent_cutoff - timedelta(days=config.TREND_WINDOW_DAYS)
        recent = [s for d, s in records if d > recent_cutoff]
        prior = [s for d, s in records if prior_cutoff < d <= recent_cutoff]
        if recent and prior:
            recent_pct = sum(recent) / len(recent) * 100
            prior_pct = sum(prior) / len(prior) * 100
            attendance_trend = round(recent_pct - prior_pct, 1)

    consecutive_absences = 0
    for _, status in reversed(records):
        if status:
            break
        consecutive_absences += 1

    return {
        "attendance_pct": attendance_pct,
        "attendance_trend": attendance_trend,
        "consecutive_absences": consecutive_absences,
        "has_attendance_data": total > 0,
    }


def _academic_features(student):
    from main_app.models import StudentResult, Subject

    # Scoped the same way as student_views.student_home: course + the
    # student's own semester, not every subject the course has ever offered.
    current_results = list(
        StudentResult.objects.filter(
            student=student,
            subject__courses=student.course,
            subject__semester=student.semester,
        ).select_related("subject")
    )

    if current_results:
        pct_list = [_total_pct(r) for r in current_results]
        academic_avg_pct = round(sum(pct_list) / len(pct_list), 1)
        failed_subjects_current = sum(1 for p in pct_list if p < config.PASS_PERCENT)
    else:
        academic_avg_pct = None
        failed_subjects_current = 0

    # All-time, across every semester's subjects -- a genuine backlog count,
    # not scoped to "current" like the count above.
    all_results = StudentResult.objects.filter(student=student).select_related("subject")
    total_backlogs = sum(1 for r in all_results if _total_pct(r) < config.PASS_PERCENT)

    num_subjects_enrolled = Subject.objects.filter(
        courses=student.course, semester=student.semester
    ).count()

    return {
        "academic_avg_pct": academic_avg_pct,
        "failed_subjects_current": failed_subjects_current,
        "total_backlogs": total_backlogs,
        "num_subjects_enrolled": num_subjects_enrolled,
        "has_results_data": bool(current_results),
    }


def build_student_features(student) -> dict:
    """Return a flat dict of features for one Student. Never raises."""
    if student.course_id is None or student.semester_id is None:
        # No course/semester assigned yet -- e.g. a just-created account
        # before HOD finishes onboarding. Nothing meaningful to compute.
        return {
            "attendance_pct": None,
            "attendance_trend": None,
            "consecutive_absences": 0,
            "academic_avg_pct": None,
            "failed_subjects_current": 0,
            "total_backlogs": 0,
            "num_subjects_enrolled": 0,
            "insufficient_data": True,
        }

    features = {}
    features.update(_attendance_features(student))
    features.update(_academic_features(student))
    has_attendance_data = features.pop("has_attendance_data")
    has_results_data = features.pop("has_results_data")
    features["insufficient_data"] = not (has_attendance_data and has_results_data)
    return features
