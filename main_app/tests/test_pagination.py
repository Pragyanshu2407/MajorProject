"""Pagination on the admin management tables: students, staff, courses,
subjects, feedback (student/staff), and leave applications (student/staff).
Each previously rendered its entire, unbounded queryset in one page.
"""
from django.test import override_settings

from main_app.hod_views import MANAGEMENT_TABLE_PAGE_SIZE
from main_app.models import (
    Course, FeedbackStaff, FeedbackStudent, LeaveReportStaff,
    LeaveReportStudent,
)
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_hod_user, create_staff_user, create_student_user

ROW_COUNT = MANAGEMENT_TABLE_PAGE_SIZE + 5  # guarantees a second page


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class ManagementTablePaginationTests(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="CSE")
        self.hod = create_hod_user("pgHOD@example.com", first_name="H", last_name="D")
        self.client.force_login(self.hod)

    def _assert_paginated(self, url, context_key, expected_total):
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        page_obj = resp.context['page_obj']
        self.assertEqual(page_obj.paginator.count, expected_total)
        self.assertEqual(len(resp.context[context_key]), MANAGEMENT_TABLE_PAGE_SIZE)
        self.assertContains(resp, 'Page 1 of')

        resp2 = self.client.get(url, {'page': 2})
        self.assertEqual(resp2.status_code, 200)
        page2 = resp2.context['page_obj']
        self.assertEqual(len(resp2.context[context_key]), expected_total - MANAGEMENT_TABLE_PAGE_SIZE)
        # Page 2 must show different rows than page 1 (no duplication/loss).
        page1_ids = {obj.pk for obj in resp.context[context_key]}
        page2_ids = {obj.pk for obj in page2}
        self.assertEqual(page1_ids & page2_ids, set())

    def test_manage_student_paginated(self):
        for i in range(ROW_COUNT):
            create_student_user(f"pgstudent{i}@example.com", course=self.course)
        self._assert_paginated('/student/manage/', 'students', ROW_COUNT)

    def test_manage_staff_paginated(self):
        for i in range(ROW_COUNT):
            create_staff_user(f"pgstaff{i}@example.com", course=self.course)
        self._assert_paginated('/staff/manage/', 'allStaff', ROW_COUNT)

    def test_manage_course_paginated(self):
        for i in range(ROW_COUNT - 1):  # -1: self.course already exists
            Course.objects.create(name=f"Course{i}")
        self._assert_paginated('/course/manage/', 'courses', ROW_COUNT)

    def test_manage_subject_paginated(self):
        from main_app.models import Subject
        staff = create_staff_user("pgsubjectstaff@example.com", course=self.course).staff
        for i in range(ROW_COUNT):
            Subject.objects.create(name=f"Subject{i}", staff=staff, credits=1)
        self._assert_paginated('/subject/manage/', 'subjects', ROW_COUNT)

    def test_student_feedback_paginated(self):
        student = create_student_user("pgfbstudent@example.com", course=self.course).student
        for i in range(ROW_COUNT):
            FeedbackStudent.objects.create(student=student, feedback=f"f{i}", reply="")
        self._assert_paginated('/student/view/feedback/', 'feedbacks', ROW_COUNT)

    def test_staff_feedback_paginated(self):
        staff = create_staff_user("pgfbstaff@example.com", course=self.course).staff
        for i in range(ROW_COUNT):
            FeedbackStaff.objects.create(staff=staff, feedback=f"f{i}", reply="")
        self._assert_paginated('/staff/view/feedback/', 'feedbacks', ROW_COUNT)

    def test_student_leave_paginated(self):
        student = create_student_user("pgleavestudent@example.com", course=self.course).student
        for i in range(ROW_COUNT):
            LeaveReportStudent.objects.create(student=student, date="2026-01-01", message=f"m{i}")
        self._assert_paginated('/student/view/leave/', 'allLeave', ROW_COUNT)

    def test_staff_leave_paginated(self):
        staff = create_staff_user("pgleavestaff@example.com", course=self.course).staff
        for i in range(ROW_COUNT):
            LeaveReportStaff.objects.create(staff=staff, date="2026-01-01", message=f"m{i}")
        self._assert_paginated('/staff/view/leave/', 'allLeave', ROW_COUNT)

    def test_small_dataset_has_no_pagination_controls(self):
        # Below one page: pagination nav shouldn't render (matches
        # _pagination.html's `{% if page_obj.paginator.num_pages > 1 %}`).
        Course.objects.create(name="OnlyOne")
        resp = self.client.get('/course/manage/')
        self.assertNotContains(resp, 'Page 1 of')
