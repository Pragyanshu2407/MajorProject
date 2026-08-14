"""Single source of truth for the student at-risk module's tunable knobs.

Nothing in main_app/risk/ or the two management commands should hardcode a
threshold, weight, or pass mark outside of this file -- change a number
here, not at the call site.
"""
from pathlib import Path

from django.conf import settings

# --- StudentResult marks scale ---
# StudentResult has no max_marks field; this scale is inferred from
# main_app/management/commands/seed_data.py's own generator (test1<=20,
# test2<=20, quiz<=10, experiential<=10, see<=50). If the real grading
# scheme differs, update these four numbers -- everything else (percentages,
# pass/fail, risk score) derives from them.
TEST1_MAX = 20
TEST2_MAX = 20
QUIZ_MAX = 10
EXPERIENTIAL_MAX = 10
SEE_MAX = 50
RESULT_TOTAL_MAX = TEST1_MAX + TEST2_MAX + QUIZ_MAX + EXPERIENTIAL_MAX + SEE_MAX  # 110

# A subject's StudentResult total below this percentage counts as failed.
PASS_PERCENT = 40.0

# Attendance/academic percentages considered "healthy" -- used only for the
# plain English explanation text, not for scoring itself.
ATTENDANCE_HEALTHY_PCT = 75.0
ACADEMIC_HEALTHY_PCT = 60.0

# Trend window: compare the most recent N days of attendance against the N
# days before that. A student needs at least MIN_TREND_RECORDS total
# attendance records for the trend to be computed at all (otherwise it's
# noise) -- see main_app/risk/features.py.
TREND_WINDOW_DAYS = 14
MIN_TREND_RECORDS = 6

# --- Heuristic risk score weights (must sum to 1.0) ---
WEIGHT_ATTENDANCE = 0.35
WEIGHT_ACADEMIC = 0.35
WEIGHT_FAILED_SUBJECTS = 0.20
WEIGHT_ATTENDANCE_TREND = 0.10

# Points added to the failed-subjects component per failed subject,
# capped at 100 (i.e. 5+ current-semester failures maxes this component out).
FAILED_SUBJECT_PENALTY_STEP = 20

# A one-point drop in attendance_trend adds this many points to the trend
# component, capped at 100.
TREND_PENALTY_MULTIPLIER = 5

# --- Risk category bands (0-100 score) ---
RISK_BAND_LOW_MAX = 39      # 0-39   -> low
RISK_BAND_MEDIUM_MAX = 69   # 40-69  -> medium
                             # 70-100 -> high

RISK_LEVEL_LOW = "low"
RISK_LEVEL_MEDIUM = "medium"
RISK_LEVEL_HIGH = "high"

# --- Model storage ---
MODEL_DIR = Path(settings.BASE_DIR) / "ml_models"
MODEL_FILE_PREFIX = "risk_model"

# Model version string used when no trained classifier is available yet and
# predictions fall back to the heuristic score alone.
HEURISTIC_ONLY_VERSION = "heuristic-only"

# Minimum number of students with at least one attendance record and one
# result on file before train_risk_model will attempt cross-validation.
# Below this, a train/test-style evaluation is not meaningful.
MIN_TRAINING_SAMPLES = 15
