"""Tests for the student at-risk prediction module (main_app/risk/).

Covers feature extraction edge cases (missing attendance/results/course,
excellent-vs-poor combinations), the heuristic scoring formula, the
Logistic Regression vs Random Forest training/comparison pipeline, the two
management commands, dashboard queries, and the object-level permission
check on the staff-side detail view.
"""
import datetime
import shutil
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from main_app.models import (
    Attendance, AttendanceReport, Course, Section, Semester, Session,
    Student, StudentRiskPrediction, StudentResult, Subject,
)
from main_app.risk import config, model as risk_model
from main_app.risk.features import build_student_features
from main_app.risk.scoring import explain_factors, heuristic_risk_score, risk_category
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_hod_user, create_staff_user, create_student_user


class IsolatedModelDirMixin:
    """Redirects main_app.risk.config.MODEL_DIR to a scratch temp dir for
    the duration of the test, so training/prediction tests never read or
    write the project's real ml_models/ directory."""

    def setUp(self):
        super().setUp()
        self._model_dir = Path(tempfile.mkdtemp(prefix="cms_test_ml_models_"))
        self._model_dir_patch = mock.patch.object(config, "MODEL_DIR", self._model_dir)
        self._model_dir_patch.start()
        self.addCleanup(self._model_dir_patch.stop)
        self.addCleanup(lambda: shutil.rmtree(self._model_dir, ignore_errors=True))


def _make_result(student, subject, total_pct):
    """Build a StudentResult scoring exactly total_pct% of RESULT_TOTAL_MAX,
    by scaling every component proportionally -- putting it all on one
    field (e.g. `see`) would cap out below 100% since no single field
    spans the full range."""
    factor = max(0.0, min(1.0, total_pct / 100))
    return StudentResult.objects.create(
        student=student, subject=subject,
        test1=config.TEST1_MAX * factor,
        test2=config.TEST2_MAX * factor,
        quiz=config.QUIZ_MAX * factor,
        experiential=config.EXPERIENTIAL_MAX * factor,
        see=config.SEE_MAX * factor,
    )


class FeatureExtractionTests(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="CSE")
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        self.section = Section.objects.create(name="A", course=self.course)
        self.semester1 = Semester.objects.create(number=1)
        self.semester2 = Semester.objects.create(number=2)

        self.staff_user = create_staff_user("teacher@example.com", course=self.course)
        self.staff = self.staff_user.staff

        self.subject1 = Subject.objects.create(name="Programming", staff=self.staff, semester=self.semester1)
        self.subject1.courses.add(self.course)

        self.student_user = create_student_user(
            "learner@example.com", course=self.course, session=self.session,
            section=self.section, semester=self.semester1,
        )
        self.student = self.student_user.student

    def _mark_attendance(self, statuses, start_date=None):
        """Create one Attendance + AttendanceReport per status, on
        consecutive days starting at start_date (default: far enough back
        that len(statuses) days all land before today)."""
        start_date = start_date or (datetime.date.today() - datetime.timedelta(days=len(statuses)))
        for i, status in enumerate(statuses):
            attendance = Attendance.objects.create(
                session=self.session, subject=self.subject1, date=start_date + datetime.timedelta(days=i),
            )
            AttendanceReport.objects.create(student=self.student, attendance=attendance, status=status)

    def test_student_with_no_course_or_semester_does_not_crash(self):
        self.student.course = None
        self.student.semester = None
        self.student.save()

        features = build_student_features(self.student)

        self.assertTrue(features["insufficient_data"])
        self.assertIsNone(features["attendance_pct"])
        self.assertIsNone(features["academic_avg_pct"])
        self.assertEqual(features["num_subjects_enrolled"], 0)

    def test_student_with_no_attendance_and_no_results(self):
        features = build_student_features(self.student)

        self.assertIsNone(features["attendance_pct"])
        self.assertIsNone(features["academic_avg_pct"])
        self.assertEqual(features["failed_subjects_current"], 0)
        self.assertEqual(features["total_backlogs"], 0)
        self.assertTrue(features["insufficient_data"])
        # Must not crash downstream either.
        score = heuristic_risk_score(features)
        self.assertEqual(score, 0.0)
        self.assertEqual(risk_category(score), config.RISK_LEVEL_LOW)

    def test_student_with_results_but_no_attendance(self):
        _make_result(self.student, self.subject1, 90)

        features = build_student_features(self.student)

        self.assertIsNone(features["attendance_pct"])
        self.assertAlmostEqual(features["academic_avg_pct"], 90.0, delta=1)
        self.assertTrue(features["insufficient_data"], "one axis missing should still flag insufficient_data")

    def test_student_with_attendance_but_no_results(self):
        self._mark_attendance([True] * 9 + [False])

        features = build_student_features(self.student)

        self.assertAlmostEqual(features["attendance_pct"], 90.0, delta=0.1)
        self.assertIsNone(features["academic_avg_pct"])
        self.assertEqual(features["failed_subjects_current"], 0)
        self.assertTrue(features["insufficient_data"])

    def test_student_with_only_one_assessment(self):
        self._mark_attendance([True] * 5)
        _make_result(self.student, self.subject1, 72)

        features = build_student_features(self.student)

        self.assertAlmostEqual(features["academic_avg_pct"], 72.0, delta=1)
        self.assertFalse(features["insufficient_data"])

    def test_excellent_attendance_poor_marks(self):
        self._mark_attendance([True] * 10)
        _make_result(self.student, self.subject1, 20)  # well below PASS_PERCENT

        features = build_student_features(self.student)
        score = heuristic_risk_score(features)
        factors = explain_factors(features)

        self.assertEqual(features["attendance_pct"], 100.0)
        self.assertEqual(features["failed_subjects_current"], 1)
        self.assertGreater(score, 0)
        self.assertIn("Current semester average is 20%", factors[0])

    def test_poor_attendance_excellent_marks(self):
        self._mark_attendance([True, False, False, False, False, False, False, True, False, False])
        _make_result(self.student, self.subject1, 95)

        features = build_student_features(self.student)
        factors = explain_factors(features)

        self.assertEqual(features["attendance_pct"], 20.0)
        self.assertEqual(features["failed_subjects_current"], 0)
        self.assertIn("Attendance is 20%", factors[0])

    def test_consecutive_absences_counts_trailing_run_only(self):
        self._mark_attendance([True, True, False, False, False])

        features = build_student_features(self.student)

        self.assertEqual(features["consecutive_absences"], 3)

    def test_total_backlogs_spans_semesters_failed_subjects_current_does_not(self):
        other_subject = Subject.objects.create(name="Old Subject", staff=self.staff, semester=self.semester2)
        other_subject.courses.add(self.course)
        _make_result(self.student, other_subject, 10)   # failing, different semester -> backlog only
        _make_result(self.student, self.subject1, 85)   # passing, current semester

        features = build_student_features(self.student)

        self.assertEqual(features["failed_subjects_current"], 0)
        self.assertEqual(features["total_backlogs"], 1)


class HeuristicScoringTests(TestCase):
    def test_perfect_profile_scores_zero_and_low(self):
        features = {
            "attendance_pct": 100.0, "academic_avg_pct": 100.0,
            "attendance_trend": 0.0, "failed_subjects_current": 0,
            "total_backlogs": 0, "consecutive_absences": 0, "insufficient_data": False,
        }
        score = heuristic_risk_score(features)
        self.assertEqual(score, 0.0)
        self.assertEqual(risk_category(score), config.RISK_LEVEL_LOW)

    def test_worst_case_profile_clamps_to_100_and_high(self):
        features = {
            "attendance_pct": 0.0, "academic_avg_pct": 0.0,
            "attendance_trend": -100.0, "failed_subjects_current": 10,
            "total_backlogs": 10, "consecutive_absences": 20, "insufficient_data": False,
        }
        score = heuristic_risk_score(features)
        self.assertEqual(score, 100.0)
        self.assertEqual(risk_category(score), config.RISK_LEVEL_HIGH)

    def test_empty_features_dict_does_not_crash(self):
        score = heuristic_risk_score({})
        self.assertEqual(score, 0.0)
        self.assertEqual(risk_category(score), config.RISK_LEVEL_LOW)

    def test_band_boundaries(self):
        self.assertEqual(risk_category(config.RISK_BAND_LOW_MAX), config.RISK_LEVEL_LOW)
        self.assertEqual(risk_category(config.RISK_BAND_LOW_MAX + 1), config.RISK_LEVEL_MEDIUM)
        self.assertEqual(risk_category(config.RISK_BAND_MEDIUM_MAX), config.RISK_LEVEL_MEDIUM)
        self.assertEqual(risk_category(config.RISK_BAND_MEDIUM_MAX + 1), config.RISK_LEVEL_HIGH)

    def test_explain_factors_reports_insufficient_data(self):
        factors = explain_factors({"insufficient_data": True})
        self.assertEqual(len(factors), 1)
        self.assertIn("Not enough", factors[0])

    def test_explain_factors_no_indicators_when_healthy(self):
        features = {
            "attendance_pct": 95.0, "academic_avg_pct": 88.0, "attendance_trend": 2.0,
            "failed_subjects_current": 0, "total_backlogs": 0, "consecutive_absences": 0,
            "insufficient_data": False,
        }
        self.assertEqual(explain_factors(features), ["No significant risk indicators detected."])


class ModelTrainingTests(IsolatedModelDirMixin, TestCase):
    def _profile(self, attendance_pct, academic_avg_pct, failed=0, trend=0.0):
        return {
            "attendance_pct": attendance_pct, "academic_avg_pct": academic_avg_pct,
            "attendance_trend": trend, "failed_subjects_current": failed,
            "total_backlogs": failed, "num_subjects_enrolled": 5,
            "consecutive_absences": 0, "insufficient_data": False,
        }

    def test_train_skips_when_only_one_class_present(self):
        feature_dicts = [self._profile(95 + i * 0.1, 90 + i * 0.1) for i in range(10)]

        result = risk_model.train(feature_dicts)

        self.assertIsNone(result["chosen_model"])
        self.assertIsNone(result["estimator"])
        self.assertTrue(any("single risk category" in w for w in result["warnings"]))
        self.assertIsNone(risk_model.save(result))
        self.assertEqual(list(config.MODEL_DIR.glob("*.joblib")), [])

    def test_train_compares_models_and_saves_with_varied_classes(self):
        feature_dicts = (
            [self._profile(95, 90) for _ in range(5)]
            + [self._profile(65, 55, failed=1) for _ in range(5)]
            + [self._profile(30, 25, failed=3, trend=-15) for _ in range(5)]
        )

        result = risk_model.train(feature_dicts)

        self.assertIn(result["chosen_model"], ("logistic_regression", "random_forest"))
        self.assertIsNotNone(result["estimator"])
        self.assertEqual(set(result["cv_metrics"].keys()), {"logistic_regression", "random_forest"})
        for metrics in result["cv_metrics"].values():
            self.assertEqual(len(metrics["confusion_matrix"]), 3)
            self.assertIn("high_risk_recall", metrics)

        version = risk_model.save(result)
        self.assertEqual(version, "v1")
        self.assertTrue((config.MODEL_DIR / "risk_model_v1.joblib").exists())
        self.assertTrue((config.MODEL_DIR / "risk_model_v1_metrics.json").exists())

        # Version increments on a second save.
        version2 = risk_model.save(risk_model.train(feature_dicts))
        self.assertEqual(version2, "v2")

        bundle = risk_model.load_latest()
        self.assertEqual(bundle["version"], "v2")
        self.assertEqual(tuple(bundle["feature_names"]), risk_model.FEATURE_NAMES)

        score, level, confidence, factors = risk_model.predict_one(self._profile(30, 25, failed=3, trend=-15), bundle)
        self.assertIn(level, (config.RISK_LEVEL_LOW, config.RISK_LEVEL_MEDIUM, config.RISK_LEVEL_HIGH))
        self.assertIsNotNone(confidence)
        self.assertGreaterEqual(confidence, 0.0)
        self.assertLessEqual(confidence, 1.0)
        self.assertTrue(factors)

    def test_load_latest_returns_none_when_nothing_trained(self):
        self.assertIsNone(risk_model.load_latest())

    def test_predict_one_falls_back_to_heuristic_without_a_bundle(self):
        features = self._profile(60, 55, failed=2, trend=-10)
        score, level, confidence, factors = risk_model.predict_one(features, bundle=None)

        self.assertEqual(score, heuristic_risk_score(features))
        self.assertEqual(level, risk_category(score))
        self.assertIsNone(confidence)


class PredictStudentRiskCommandTests(IsolatedModelDirMixin, MediaIsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.course = Course.objects.create(name="CSE")
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        self.semester = Semester.objects.create(number=1)
        self.staff = create_staff_user("teacher@example.com", course=self.course).staff
        self.subject = Subject.objects.create(name="Programming", staff=self.staff, semester=self.semester)
        self.subject.courses.add(self.course)
        self.student = create_student_user(
            "learner@example.com", course=self.course, session=self.session, semester=self.semester,
        ).student

    def test_creates_one_prediction_per_student_and_is_idempotent(self):
        out = StringIO()
        call_command("predict_student_risk", stdout=out)

        self.assertEqual(StudentRiskPrediction.objects.count(), 1)
        self.assertIn("Students analyzed: 1", out.getvalue())
        self.assertIn("Predictions updated successfully.", out.getvalue())

        first_id = StudentRiskPrediction.objects.get().id

        call_command("predict_student_risk", stdout=StringIO())
        self.assertEqual(StudentRiskPrediction.objects.count(), 1, "must update in place, not duplicate")
        self.assertEqual(StudentRiskPrediction.objects.get().id, first_id)

    def test_single_student_filter(self):
        other_student = create_student_user(
            "other@example.com", course=self.course, session=self.session, semester=self.semester,
        ).student

        call_command("predict_student_risk", student=self.student.id, stdout=StringIO())

        self.assertEqual(StudentRiskPrediction.objects.count(), 1)
        self.assertEqual(StudentRiskPrediction.objects.get().student_id, self.student.id)
        self.assertFalse(StudentRiskPrediction.objects.filter(student=other_student).exists())

    def test_uses_heuristic_only_version_without_a_trained_model(self):
        call_command("predict_student_risk", stdout=StringIO())
        prediction = StudentRiskPrediction.objects.get()
        self.assertEqual(prediction.model_version, config.HEURISTIC_ONLY_VERSION)
        self.assertIsNone(prediction.confidence)


class TrainRiskModelCommandTests(IsolatedModelDirMixin, MediaIsolatedTestCase):
    def test_smoke_runs_without_error_on_empty_and_real_data(self):
        # No students at all.
        out = StringIO()
        call_command("train_risk_model", stdout=out)
        self.assertIn("No students found", out.getvalue())

        # A couple of students with real data -- just needs to not crash;
        # ModelTrainingTests covers the actual CV/comparison logic.
        course = Course.objects.create(name="CSE")
        session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        semester = Semester.objects.create(number=1)
        staff = create_staff_user("teacher@example.com", course=course).staff
        subject = Subject.objects.create(name="Programming", staff=staff, semester=semester)
        subject.courses.add(course)
        for i in range(3):
            student = create_student_user(
                f"learner{i}@example.com", course=course, session=session, semester=semester,
            ).student
            StudentResult.objects.create(student=student, subject=subject, see=45)

        out2 = StringIO()
        call_command("train_risk_model", stdout=out2)
        self.assertIn("Students with usable attendance + marks data", out2.getvalue())


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class RiskDashboardViewTests(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="CSE")
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        self.semester = Semester.objects.create(number=1)
        self.hod_user = create_hod_user("hod@example.com")

        self.high_student = create_student_user(
            "high@example.com", course=self.course, session=self.session, semester=self.semester,
        ).student
        self.low_student = create_student_user(
            "low@example.com", course=self.course, session=self.session, semester=self.semester,
        ).student

        StudentRiskPrediction.objects.create(
            student=self.high_student, risk_score=85.0, risk_level=StudentRiskPrediction.RISK_HIGH,
            model_version="heuristic-only",
        )
        StudentRiskPrediction.objects.create(
            student=self.low_student, risk_score=5.0, risk_level=StudentRiskPrediction.RISK_LOW,
            model_version="heuristic-only",
        )

        self.client.force_login(self.hod_user)

    def test_summary_counts(self):
        resp = self.client.get(reverse("risk_dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["summary"]["high"], 1)
        self.assertEqual(resp.context["summary"]["low"], 1)
        self.assertEqual(resp.context["summary"]["medium"], 0)

    def test_filter_by_risk_level(self):
        resp = self.client.get(reverse("risk_dashboard"), {"risk": "high"})
        students = [p.student_id for p in resp.context["predictions"]]
        self.assertEqual(students, [self.high_student.id])

    def test_search_by_name(self):
        resp = self.client.get(reverse("risk_dashboard"), {"q": "high@example.com"})
        students = [p.student_id for p in resp.context["predictions"]]
        self.assertEqual(students, [self.high_student.id])

    def test_detail_view_shows_prediction(self):
        resp = self.client.get(reverse("admin_student_risk_detail", args=[self.high_student.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["prediction"].risk_level, StudentRiskPrediction.RISK_HIGH)

    def test_detail_view_handles_missing_prediction_gracefully(self):
        unanalyzed = create_student_user(
            "unanalyzed@example.com", course=self.course, session=self.session, semester=self.semester,
        ).student
        resp = self.client.get(reverse("admin_student_risk_detail", args=[unanalyzed.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.context["prediction"])


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class StaffRiskDetailPermissionTests(MediaIsolatedTestCase):
    def setUp(self):
        from main_app.models import ProctorAssignment

        self.course = Course.objects.create(name="CSE")
        self.proctor = create_staff_user("proctor@example.com", course=self.course).staff
        self.other_staff = create_staff_user("other@example.com", course=self.course).staff

        self.own_student = create_student_user("own@example.com", course=self.course).student
        self.other_student = create_student_user("stranger@example.com", course=self.course).student
        ProctorAssignment.objects.create(proctor=self.proctor, student=self.own_student, active=True)

        StudentRiskPrediction.objects.create(
            student=self.own_student, risk_score=10.0, risk_level=StudentRiskPrediction.RISK_LOW,
            model_version="heuristic-only",
        )

        self.client.force_login(self.proctor.admin)

    def test_proctor_can_view_own_proctee(self):
        resp = self.client.get(reverse("staff_student_risk_detail", args=[self.own_student.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["student"].id, self.own_student.id)

    def test_proctor_cannot_view_unrelated_student(self):
        from django.contrib.messages import get_messages

        resp = self.client.get(reverse("staff_student_risk_detail", args=[self.other_student.id]))
        self.assertRedirects(resp, reverse("proctor_dashboard"))

        messages = list(get_messages(resp.wsgi_request))
        self.assertTrue(any("not the proctor" in str(m) for m in messages))
