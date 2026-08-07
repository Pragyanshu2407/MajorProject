"""Object-level authorization on staff_views.py's attendance/result
endpoints: a staff member must not be able to act on a subject they don't
teach, just by knowing/guessing another subject's ID. See the "Object-Level
Authorization" hardening this codebase went through -- these tests pin that
behavior down so a future change can't silently reopen it.
"""
import datetime
import json

from django.test import override_settings

from main_app.models import (
    Attendance, AttendanceReport, Course, Session, StudentResult, Subject,
)
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user, create_student_user


# staff_add_result always re-renders a full page template (success or
# rejection alike), which pulls in {% static %} tags. The project's real
# STATICFILES_STORAGE (CompressedManifestStaticFilesStorage) needs a
# collectstatic-built manifest that doesn't exist in this test run --
# swap to the plain storage, which resolves static() calls without one.
@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class CrossStaffAuthorizationTests(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="CSE")
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")

        self.staff_a_user = create_staff_user("staffa@example.com", course=self.course)
        self.staff_a = self.staff_a_user.staff
        self.staff_b_user = create_staff_user("staffb@example.com", course=self.course)
        self.staff_b = self.staff_b_user.staff

        self.subject_a = Subject.objects.create(name="Maths", staff=self.staff_a, credits=3)
        self.subject_a.courses.add(self.course)
        self.subject_b = Subject.objects.create(name="Physics", staff=self.staff_b, credits=3)
        self.subject_b.courses.add(self.course)

        self.student_user = create_student_user(
            "student@example.com", course=self.course, session=self.session,
        )
        self.student = self.student_user.student

        self.attendance_b = Attendance.objects.create(
            session=self.session, subject=self.subject_b, date=datetime.date.today(),
        )
        AttendanceReport.objects.create(student=self.student, attendance=self.attendance_b, status=True)
        StudentResult.objects.create(student=self.student, subject=self.subject_b, test1=10)

        self.client.force_login(self.staff_a_user)

    def test_get_sections_rejects_other_staffs_subject(self):
        resp = self.client.post('/staff/get_sections/', {'subject': self.subject_b.id})
        self.assertEqual(resp.status_code, 403)

    def test_get_students_rejects_other_staffs_subject(self):
        resp = self.client.post('/staff/get_students/', {
            'subject': self.subject_b.id, 'session': self.session.id,
        })
        self.assertEqual(resp.status_code, 403)

    def test_save_attendance_rejects_other_staffs_subject(self):
        resp = self.client.post('/staff/attendance/save/', {
            'student_ids': json.dumps([{'id': self.student.id, 'status': True}]),
            'date': str(datetime.date.today()),
            'subject': self.subject_b.id,
            'session': self.session.id,
        })
        self.assertEqual(resp.status_code, 403)
        # And no attendance row was actually created for it.
        self.assertEqual(Attendance.objects.filter(subject=self.subject_b).count(), 1)

    def test_get_student_attendance_rejects_other_staffs_subject(self):
        resp = self.client.post('/staff/attendance/fetch/', {'attendance_date_id': self.attendance_b.id})
        self.assertEqual(resp.status_code, 403)

    def test_update_attendance_rejects_other_staffs_subject(self):
        resp = self.client.post('/staff/attendance/update/save/', {
            'student_ids': json.dumps([{'id': self.student_user.id, 'status': False}]),
            'date': self.attendance_b.id,
        })
        self.assertEqual(resp.status_code, 403)
        report = AttendanceReport.objects.get(student=self.student, attendance=self.attendance_b)
        self.assertTrue(report.status, "attendance must be unchanged after a rejected update")

    def test_add_result_rejects_other_staffs_subject(self):
        self.client.post('/staff/result/add/', {
            'student_list': self.student.id, 'subject': self.subject_b.id,
            'test1': '99', 'test2': '99', 'quiz': '99', 'experiential': '99', 'see': '99',
        })
        result = StudentResult.objects.get(student=self.student, subject=self.subject_b)
        self.assertEqual(result.test1, 10, "result must be unchanged after a rejected update")

    def test_fetch_student_result_rejects_other_staffs_subject(self):
        resp = self.client.post('/staff/result/fetch/', {
            'subject': self.subject_b.id, 'student': self.student.id,
        })
        self.assertEqual(resp.content, b'False')

    def test_staff_can_still_act_on_their_own_subject(self):
        resp = self.client.post('/staff/get_sections/', {'subject': self.subject_a.id})
        self.assertEqual(resp.status_code, 200)

        resp = self.client.post('/staff/attendance/save/', {
            'student_ids': json.dumps([{'id': self.student.id, 'status': True}]),
            'date': str(datetime.date.today()),
            'subject': self.subject_a.id,
            'session': self.session.id,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content, b'OK')
