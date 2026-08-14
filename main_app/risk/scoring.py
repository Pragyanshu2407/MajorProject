"""Transparent, hand-built risk scoring -- not a black box.

This heuristic is the source of truth for training labels (see model.py),
the fallback score used whenever no trained classifier is available, and the
plain-English explanation engine. It intentionally only combines four
components; consecutive_absences and total_backlogs are still shown in
explain_factors() as supporting context, but are not part of the 0-100
score itself, to keep the formula legible.
"""
from . import config


def heuristic_risk_score(features: dict) -> float:
    """Return a 0-100 score, higher = more at-risk. Never raises."""
    attendance_pct = features.get("attendance_pct")
    academic_avg_pct = features.get("academic_avg_pct")
    attendance_trend = features.get("attendance_trend")
    failed = features.get("failed_subjects_current") or 0

    # Missing signals default to the best case (no penalty) rather than
    # fabricating risk out of an absence of data -- insufficient_data is the
    # flag callers should surface separately to mean "not confident yet".
    attendance_pct = 100.0 if attendance_pct is None else attendance_pct
    academic_avg_pct = 100.0 if academic_avg_pct is None else academic_avg_pct
    attendance_trend = 0.0 if attendance_trend is None else attendance_trend

    attendance_component = max(0.0, 100.0 - attendance_pct)
    academic_component = max(0.0, 100.0 - academic_avg_pct)
    failed_component = min(100.0, failed * config.FAILED_SUBJECT_PENALTY_STEP)
    trend_component = min(100.0, max(0.0, -attendance_trend) * config.TREND_PENALTY_MULTIPLIER)

    score = (
        config.WEIGHT_ATTENDANCE * attendance_component
        + config.WEIGHT_ACADEMIC * academic_component
        + config.WEIGHT_FAILED_SUBJECTS * failed_component
        + config.WEIGHT_ATTENDANCE_TREND * trend_component
    )
    return round(min(100.0, max(0.0, score)), 1)


def risk_category(score: float) -> str:
    if score <= config.RISK_BAND_LOW_MAX:
        return config.RISK_LEVEL_LOW
    if score <= config.RISK_BAND_MEDIUM_MAX:
        return config.RISK_LEVEL_MEDIUM
    return config.RISK_LEVEL_HIGH


def explain_factors(features: dict, max_factors: int = 4) -> list:
    """Plain-English reasons behind the score, most significant first."""
    if features.get("insufficient_data"):
        return ["Not enough attendance and/or marks history yet for a reliable assessment."]

    attendance_pct = features.get("attendance_pct")
    academic_avg_pct = features.get("academic_avg_pct")
    attendance_trend = features.get("attendance_trend")
    failed = features.get("failed_subjects_current") or 0
    backlogs = features.get("total_backlogs") or 0
    consecutive = features.get("consecutive_absences") or 0

    candidates = []  # (weighted_points, text) -- points only drive ordering

    if attendance_pct is not None and attendance_pct < config.ATTENDANCE_HEALTHY_PCT:
        points = max(0.0, 100.0 - attendance_pct) * config.WEIGHT_ATTENDANCE
        candidates.append((
            points,
            f"Attendance is {attendance_pct:.0f}%, below the {config.ATTENDANCE_HEALTHY_PCT:.0f}% healthy threshold",
        ))

    if academic_avg_pct is not None and academic_avg_pct < config.ACADEMIC_HEALTHY_PCT:
        points = max(0.0, 100.0 - academic_avg_pct) * config.WEIGHT_ACADEMIC
        candidates.append((points, f"Current semester average is {academic_avg_pct:.0f}%"))

    if failed:
        points = min(100.0, failed * config.FAILED_SUBJECT_PENALTY_STEP) * config.WEIGHT_FAILED_SUBJECTS
        plural = "s" if failed != 1 else ""
        candidates.append((points, f"{failed} subject{plural} below the pass mark this semester"))

    if attendance_trend is not None and attendance_trend < 0:
        points = min(100.0, -attendance_trend * config.TREND_PENALTY_MULTIPLIER) * config.WEIGHT_ATTENDANCE_TREND
        candidates.append((
            points,
            f"Attendance declined by {abs(attendance_trend):.0f} points over the last {config.TREND_WINDOW_DAYS} days",
        ))

    # Contextual only -- not part of the scored formula, so ranked below any
    # scored factor above but still worth showing when there's room.
    if backlogs and backlogs != failed:
        plural = "s" if backlogs != 1 else ""
        candidates.append((0.0, f"{backlogs} subject{plural} below the pass mark across all semesters on record"))

    if consecutive >= 3:
        candidates.append((0.0, f"{consecutive} consecutive absences in the most recent classes"))

    candidates.sort(key=lambda c: c[0], reverse=True)
    factors = [text for _, text in candidates[:max_factors]]
    return factors or ["No significant risk indicators detected."]
