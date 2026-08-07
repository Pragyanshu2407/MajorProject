"""REST API: JWT auth, per-endpoint behavior, and -- most importantly --
that one authenticated user can never see another's data through it.
"""
import datetime
import json

from main_app.models import (
    Attendance, AttendanceReport, Course, NotificationStudent, Room,
    Section, Semester, Session, StudentResult, Subject, TimetableEntry,
)
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user, create_student_user


class ApiTestBase(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="B.Tech CS")
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        self.section = Section.objects.create(name="A", course=self.course)
        self.semester = Semester.objects.create(number=3)
        self.room = Room.objects.create(name="R101", capacity=60)

        self.staff_user = create_staff_user("apistaff@example.com", course=self.course)
        self.staff = self.staff_user.staff
        self.subject = Subject.objects.create(name="Data Structures", staff=self.staff, credits=4)
        self.subject.courses.add(self.course)

        self.student_a_user = create_student_user(
            "studenta@example.com", course=self.course, session=self.session,
            section=self.section, semester=self.semester,
        )
        self.student_a = self.student_a_user.student
        self.student_b_user = create_student_user(
            "studentb@example.com", course=self.course, session=self.session, section=self.section,
        )
        self.student_b = self.student_b_user.student

        self.attendance = Attendance.objects.create(
            session=self.session, subject=self.subject, date=datetime.date.today(),
        )
        AttendanceReport.objects.create(student=self.student_a, attendance=self.attendance, status=True)
        AttendanceReport.objects.create(student=self.student_b, attendance=self.attendance, status=False)

        StudentResult.objects.create(student=self.student_a, subject=self.subject, test1=18)
        StudentResult.objects.create(student=self.student_b, subject=self.subject, test1=1)

        NotificationStudent.objects.create(student=self.student_a, message="Notice for A")
        NotificationStudent.objects.create(student=self.student_b, message="Notice for B")

        TimetableEntry.objects.create(
            session=self.session, course=self.course, section=self.section, subject=self.subject,
            staff=self.staff, room=self.room, day="Mon", period_number=1, duration_periods=1,
        )

    def login(self, email, password="pass12345"):
        resp = self.client.post('/api/v1/auth/token/', {'email': email, 'password': password},
                                 content_type='application/json')
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()['access'], resp.json()['refresh']

    def auth_get(self, path, access):
        return self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {access}')


class AuthTests(ApiTestBase):
    def test_unauthenticated_request_rejected(self):
        resp = self.client.get('/api/v1/me/')
        self.assertEqual(resp.status_code, 401)

    def test_wrong_password_rejected(self):
        resp = self.client.post('/api/v1/auth/token/', {
            'email': 'studenta@example.com', 'password': 'wrong',
        }, content_type='application/json')
        self.assertEqual(resp.status_code, 401)

    def test_login_then_refresh(self):
        access, refresh = self.login('studenta@example.com')
        resp = self.client.post('/api/v1/auth/token/refresh/', json.dumps({'refresh': refresh}),
                                 content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('access', resp.json())

    def test_unsupported_version_rejected(self):
        access, _ = self.login('studenta@example.com')
        resp = self.client.get('/api/v99/me/', HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(resp.status_code, 404)

    def test_website_session_login_unaffected_by_api_middleware_exemption(self):
        resp = self.client.get('/staff/home/')
        self.assertEqual(resp.status_code, 302)


class MeEndpointTests(ApiTestBase):
    def test_student_profile_shape(self):
        access, _ = self.login('studenta@example.com')
        resp = self.auth_get('/api/v1/me/', access)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['role'], 'student')
        self.assertEqual(data['email'], 'studenta@example.com')
        self.assertEqual(data['course'], 'B.Tech CS')
        self.assertEqual(data['section'], 'A')

    def test_staff_profile_shape(self):
        access, _ = self.login('apistaff@example.com')
        resp = self.auth_get('/api/v1/me/', access)
        data = resp.json()
        self.assertEqual(data['role'], 'staff')
        self.assertIsNone(data['section'])


class DataIsolationTests(ApiTestBase):
    """The single most important property of this API: one user's token
    must never surface another user's rows."""

    def test_attendance_only_shows_own_records(self):
        access, _ = self.login('studenta@example.com')
        resp = self.auth_get('/api/v1/attendance/', access)
        body = resp.json()
        self.assertEqual(body['count'], 1)
        self.assertTrue(body['results'][0]['status'])

    def test_results_only_shows_own_records(self):
        access, _ = self.login('studenta@example.com')
        resp = self.auth_get('/api/v1/results/', access)
        body = resp.json()
        self.assertEqual(body['count'], 1)
        self.assertEqual(body['results'][0]['test1'], 18.0)

    def test_notifications_only_shows_own_records(self):
        access, _ = self.login('studenta@example.com')
        resp = self.auth_get('/api/v1/notifications/', access)
        body = resp.json()
        self.assertEqual(body['count'], 1)
        self.assertEqual(body['results'][0]['message'], "Notice for A")

    def test_staff_gets_empty_attendance_not_an_error_or_leak(self):
        access, _ = self.login('apistaff@example.com')
        resp = self.auth_get('/api/v1/attendance/', access)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['count'], 0)

    def test_staff_sees_their_own_timetable(self):
        access, _ = self.login('apistaff@example.com')
        resp = self.auth_get('/api/v1/timetable/', access)
        body = resp.json()
        self.assertEqual(body['count'], 1)
        self.assertEqual(body['results'][0]['subject'], 'Data Structures')


class FilteringTests(ApiTestBase):
    def test_attendance_filter_by_subject(self):
        access, _ = self.login('studenta@example.com')
        resp = self.auth_get(f'/api/v1/attendance/?subject={self.subject.id}', access)
        self.assertEqual(resp.json()['count'], 1)

        resp = self.auth_get('/api/v1/attendance/?subject=999999', access)
        self.assertEqual(resp.json()['count'], 0)


class LeaveAndFcmTokenTests(ApiTestBase):
    def test_submit_leave_then_list_it(self):
        access, _ = self.login('studenta@example.com')
        resp = self.client.post('/api/v1/leave/', json.dumps({
            'date': '2026-08-10', 'message': 'Sick leave',
        }), content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(resp.status_code, 201)

        resp = self.auth_get('/api/v1/leave/', access)
        body = resp.json()
        self.assertEqual(body['count'], 1)
        self.assertEqual(body['results'][0]['message'], 'Sick leave')

    def test_leave_history_is_isolated_per_user(self):
        access_a, _ = self.login('studenta@example.com')
        self.client.post('/api/v1/leave/', json.dumps({'date': '2026-08-10', 'message': 'A leave'}),
                          content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {access_a}')

        access_b, _ = self.login('studentb@example.com')
        resp = self.auth_get('/api/v1/leave/', access_b)
        self.assertEqual(resp.json()['count'], 0)

    def test_register_fcm_token(self):
        access, _ = self.login('studenta@example.com')
        resp = self.client.post('/api/v1/fcm-token/', json.dumps({'token': 'device-xyz'}),
                                 content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(resp.status_code, 200)
        self.student_a_user.refresh_from_db()
        self.assertEqual(self.student_a_user.fcm_token, 'device-xyz')
