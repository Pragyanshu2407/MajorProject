"""Query-count regression tests for the three dashboard views.

Before this optimization pass:
- admin_home:   ~71 queries (most computing chart data hod_template/home_content.html
                doesn't even render -- see _build_admin_dashboard_context for
                what got deleted vs. what got reduced to annotate()/TruncDate
                aggregates).
- staff_home:   O(number of subjects taught) -- one query per subject for its
                attendance count, plus 7 queries for the notification trend.
- student_home: O(number of subjects in the student's course) -- two queries
                per subject (present/absent), plus 7 for the notification trend.

These assert a fixed upper bound so a future change that reintroduces a
per-row query loop breaks the test immediately, and separately verify the
aggregated numbers are actually correct, not just "fewer queries."
"""
import datetime

from django.test import Client, override_settings
from django.utils import timezone

from main_app.models import (
    Attendance, AttendanceReport, Course, FeedbackStaff, FeedbackStudent,
    LeaveReportStaff, LeaveReportStudent, NotificationStaff,
    NotificationStudent, Session, Subject,
)
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user, create_student_user


# staff_home/student_home render full page templates with {% static %} tags
# -- see the identical note in test_object_level_permissions.py.
@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class DashboardQueryCountTests(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="CSE")
        self.staff_user = create_staff_user(
            "qostaff@example.com", course=self.course, first_name="Jane", last_name="Doe",
        )
        self.staff = self.staff_user.staff
        self.subjects = [
            Subject.objects.create(name=f"Sub{i}", staff=self.staff, credits=2) for i in range(3)
        ]
        for s in self.subjects:
            s.courses.add(self.course)
        self.students = [
            create_student_user(f"qostudent{i}@example.com", course=self.course).student
            for i in range(4)
        ]

        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        today = timezone.now().date()
        # 3 attendance sessions (one per subject), each with all 4 students
        # marked -- status alternates so present/absent counts differ.
        for i, subject in enumerate(self.subjects):
            attendance = Attendance.objects.create(
                session=self.session, subject=subject, date=today - datetime.timedelta(days=i),
            )
            for student in self.students:
                AttendanceReport.objects.create(student=student, attendance=attendance, status=(i % 2 == 0))

        for i in range(5):
            NotificationStaff.objects.create(staff=self.staff, message=f"n{i}")
            NotificationStudent.objects.create(student=self.students[0], message=f"n{i}")
            FeedbackStudent.objects.create(student=self.students[0], feedback="f", reply="")
            FeedbackStaff.objects.create(staff=self.staff, feedback="f", reply="")

        LeaveReportStudent.objects.create(student=self.students[0], date="2026-01-01", message="m")
        LeaveReportStaff.objects.create(staff=self.staff, date="2026-01-01", message="m")

    def test_admin_home_query_count_and_correctness(self):
        from main_app.hod_views import _build_admin_dashboard_context

        with self.assertNumQueries(9):
            result = _build_admin_dashboard_context()

        self.assertEqual(result['total_students'], 4)
        self.assertEqual(result['total_staff'], 1)
        self.assertEqual(result['total_course'], 1)
        self.assertEqual(result['total_subject'], 3)
        # 3 attendance records land on today, today-1, today-2 -- the last
        # 3 entries of the 14-day trend.
        self.assertEqual(result['att_counts'][-3:], [1, 1, 1])
        self.assertEqual(sum(result['att_counts']), 3)
        # 5 feedback rows each, all created "now" -- land on the last day.
        self.assertEqual(result['fb_student'][-1], 5)
        self.assertEqual(result['fb_staff'][-1], 5)
        self.assertEqual(result['leave_comp_json'], '{"student": 1, "staff": 1}')

    def test_staff_home_query_count_and_correctness(self):
        client = Client()
        client.force_login(self.staff_user)
        # 10 for the dashboard stats/charts (unchanged) + 1 for the
        # timetable-grid widget on the same page (single select_related
        # query, not per-row -- see test_query_counts_stay_flat_as_data_grows).
        with self.assertNumQueries(11):
            resp = client.get('/staff/home/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(sorted(resp.context['subject_list']), sorted(s.name for s in self.subjects))
        # attendance_list/total_attendance count Attendance *sessions* (one
        # per subject in setUp), not per-student AttendanceReport rows --
        # matches the original Attendance.objects.filter(subject=subject).count().
        self.assertEqual(sum(resp.context['attendance_list']), 3)
        self.assertEqual(resp.context['total_attendance'], 3)
        self.assertEqual(sum(resp.context['notif_counts']), 5)

    def test_student_home_query_count_and_correctness(self):
        client = Client()
        client.force_login(self.students[0].admin)
        # 10 for the dashboard stats/charts (unchanged) + 1 for the
        # timetable-grid widget on the same page (single select_related
        # query, not per-row).
        with self.assertNumQueries(11):
            resp = client.get('/student/home/')
        self.assertEqual(resp.status_code, 200)
        # student[0] is present for i=0,2 (even) and absent for i=1 (odd) --
        # 2 present + 1 absent across the 3 subjects.
        self.assertEqual(sum(resp.context['data_present']), 2)
        self.assertEqual(sum(resp.context['data_absent']), 1)
        self.assertEqual(resp.context['total_attendance'], 3)
        self.assertEqual(sum(resp.context['notif_counts']), 5)

    def test_query_counts_stay_flat_as_data_grows(self):
        # The whole point of annotate()-based aggregation: adding more rows
        # must not add more queries. Add 5 more subjects (with attendance)
        # and 10 more students, then re-measure -- same query count as setUp's
        # smaller dataset.
        for i in range(5):
            extra_subject = Subject.objects.create(name=f"Extra{i}", staff=self.staff, credits=1)
            extra_subject.courses.add(self.course)
            att = Attendance.objects.create(
                session=self.session, subject=extra_subject, date=timezone.now().date(),
            )
            AttendanceReport.objects.create(student=self.students[0], attendance=att, status=True)
        for i in range(10):
            create_student_user(f"extra{i}@example.com", course=self.course)

        from main_app.hod_views import _build_admin_dashboard_context
        with self.assertNumQueries(9):
            _build_admin_dashboard_context()

        client = Client()
        client.force_login(self.staff_user)
        with self.assertNumQueries(11):
            client.get('/staff/home/')
