from django.test import TestCase

from main_app.models import (
    Course, Room, Section, Semester, Session, StaffUnavailability,
    Subject, TimetableEntry,
)
from main_app.scheduling import _is_lab_subject, generate_for_session
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user


class GenerateForSessionTests(MediaIsolatedTestCase):
    def setUp(self):
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        self.course = Course.objects.create(name="CSE")
        self.section = Section.objects.create(course=self.course, name="A")
        self.staff = create_staff_user("sched-staff@example.com", course=self.course).staff
        self.room = Room.objects.create(name="R1", capacity=30)

    def _make_subject(self, name, credits, sections=None):
        subject = Subject.objects.create(name=name, staff=self.staff, credits=credits)
        subject.courses.add(self.course)
        for section in (sections if sections is not None else [self.section]):
            subject.sections.add(section)
        return subject

    def test_schedules_up_to_weekly_credits(self):
        self._make_subject("Algorithms", credits=3)
        result = generate_for_session(self.session)
        entries = TimetableEntry.objects.filter(session=self.session)
        self.assertEqual(entries.count(), 3)
        self.assertEqual(result["created"], 3)

    def test_zero_credit_subject_is_skipped_entirely(self):
        self._make_subject("Seminar", credits=0)
        generate_for_session(self.session)
        self.assertEqual(TimetableEntry.objects.filter(session=self.session).count(), 0)

    def test_subject_with_no_course_is_skipped(self):
        subject = Subject.objects.create(name="Orphan", staff=self.staff, credits=2)
        # Deliberately not adding any course
        generate_for_session(self.session)
        self.assertEqual(TimetableEntry.objects.filter(subject=subject).count(), 0)

    def test_subject_with_no_sections_for_course_is_skipped(self):
        # courses.add() but sections left empty -- scheduling.py explicitly
        # skips subjects with no section assignment for a course, since it
        # can't build a section-scoped timetable entry otherwise.
        subject = Subject.objects.create(name="NoSections", staff=self.staff, credits=2)
        subject.courses.add(self.course)
        generate_for_session(self.session)
        self.assertEqual(TimetableEntry.objects.filter(subject=subject).count(), 0)

    def test_does_not_exceed_credits_when_entries_already_exist(self):
        subject = self._make_subject("Databases", credits=2)
        TimetableEntry.objects.create(
            session=self.session, course=self.course, section=self.section,
            subject=subject, staff=self.staff, room=self.room,
            day="Mon", period_number=1, duration_periods=1,
        )
        generate_for_session(self.session)
        # 1 pre-existing + at most 1 more = 2 total, never 3+.
        self.assertLessEqual(TimetableEntry.objects.filter(subject=subject).count(), 2)

    def test_lab_subject_gets_two_period_block(self):
        self._make_subject("Networks Lab", credits=1)
        generate_for_session(self.session)
        entries = TimetableEntry.objects.filter(session=self.session)
        self.assertEqual(entries.count(), 1)
        entry = entries.first()
        self.assertTrue(entry.is_lab)
        self.assertEqual(entry.duration_periods, 2)

    def test_respects_staff_unavailability(self):
        # Mark the staff unavailable for the entire week except nothing --
        # block every period on every day the generator could use, and
        # confirm it produces zero entries rather than violating the block.
        for day in ["Mon", "Tue", "Wed", "Thu", "Fri"]:
            for period in range(1, 7):
                StaffUnavailability.objects.create(
                    staff=self.staff, session=self.session, day=day,
                    period_number=period, duration_periods=1,
                )
        self._make_subject("Fully Blocked Subject", credits=2)
        result = generate_for_session(self.session)
        self.assertEqual(TimetableEntry.objects.filter(session=self.session).count(), 0)
        self.assertEqual(result["created"], 0)

    def test_no_rooms_available_skips_gracefully_without_crashing(self):
        Room.objects.all().delete()
        self._make_subject("Homeless Subject", credits=2)
        result = generate_for_session(self.session)
        self.assertEqual(result["created"], 0)
        self.assertEqual(TimetableEntry.objects.filter(session=self.session).count(), 0)

    def test_does_not_double_book_staff_across_subjects(self):
        # Two subjects taught by the same staff, both with enough credits to
        # fill the week -- the generator must never create two entries for
        # this staff in the same session/day/period (TimetableEntry.clean()
        # would reject it, but scheduling.py should avoid triggering that in
        # the first place via its own pre-checks).
        self._make_subject("Subject One", credits=5)
        self._make_subject("Subject Two", credits=5)
        generate_for_session(self.session)

        seen_slots = set()
        for entry in TimetableEntry.objects.filter(session=self.session, staff=self.staff):
            for p in range(entry.period_number, entry.period_number + entry.duration_periods):
                slot = (entry.day, p)
                self.assertNotIn(slot, seen_slots, "staff double-booked at %s" % (slot,))
                seen_slots.add(slot)


class IsLabSubjectTests(TestCase):
    def test_detects_lab_by_name(self):
        self.assertTrue(_is_lab_subject(type("S", (), {"name": "Physics Lab"})()))
        self.assertTrue(_is_lab_subject(type("S", (), {"name": "DBMS Practical"})()))

    def test_regular_subject_is_not_a_lab(self):
        self.assertFalse(_is_lab_subject(type("S", (), {"name": "Algorithms"})()))
