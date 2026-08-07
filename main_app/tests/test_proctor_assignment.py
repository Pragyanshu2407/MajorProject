from django.core.exceptions import ValidationError

from main_app.models import Course, ProctorAssignment
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user, create_student_user


class ProctorAssignmentCleanTests(MediaIsolatedTestCase):
    def setUp(self):
        self.course = Course.objects.create(name="CSE")
        self.other_course = Course.objects.create(name="ECE")
        self.proctor = create_staff_user("proctor@example.com", course=self.course).staff
        self.student = create_student_user("proctee@example.com", course=self.course).student

    def test_valid_assignment_passes(self):
        ProctorAssignment(proctor=self.proctor, student=self.student).full_clean()

    def test_mismatched_course_rejected(self):
        other_student = create_student_user("mismatched@example.com", course=self.other_course).student
        with self.assertRaises(ValidationError) as ctx:
            ProctorAssignment(proctor=self.proctor, student=other_student).clean()
        self.assertIn("same course", str(ctx.exception))

    def test_cap_exceeded_rejected(self):
        # Fill the proctor up to the cap (25) with distinct active students.
        for i in range(25):
            student = create_student_user(f"capstudent{i}@example.com", course=self.course).student
            ProctorAssignment.objects.create(proctor=self.proctor, student=student, active=True)

        overflow_student = create_student_user("overflow@example.com", course=self.course).student
        with self.assertRaises(ValidationError) as ctx:
            ProctorAssignment(proctor=self.proctor, student=overflow_student).clean()
        self.assertIn("Proctor load exceeded", str(ctx.exception))

    def test_inactive_assignments_dont_count_toward_cap(self):
        for i in range(25):
            student = create_student_user(f"inactive{i}@example.com", course=self.course).student
            ProctorAssignment.objects.create(proctor=self.proctor, student=student, active=False)

        # All 25 existing assignments are inactive, so a new one should
        # still be allowed -- the cap only counts active=True.
        new_student = create_student_user("roomleft@example.com", course=self.course).student
        ProctorAssignment(proctor=self.proctor, student=new_student).full_clean()
