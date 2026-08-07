from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone

from main_app.models import (
    Course, ExtraClassSchedule, Room, Session, StaffUnavailability,
    Subject, TimetableEntry,
)
from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user


def _next_monday_9am():
    now = timezone.now()
    days_ahead = (0 - now.weekday()) % 7 or 7  # next Monday, not today even if today is Monday
    target = (now + timedelta(days=days_ahead)).replace(hour=9, minute=0, second=0, microsecond=0)
    return target


class ExtraClassScheduleCleanTests(MediaIsolatedTestCase):
    def setUp(self):
        self.session = Session.objects.create(start_year="2024-01-01", end_year="2025-01-01")
        self.course = Course.objects.create(name="CSE")
        self.other_course = Course.objects.create(name="ECE")
        self.staff = create_staff_user("extra-staff@example.com", course=self.course).staff
        self.other_staff = create_staff_user("other-staff@example.com", course=self.course).staff
        self.room = Room.objects.create(name="R1", capacity=30)
        self.subject = Subject.objects.create(name="Compilers", staff=self.staff, credits=3)
        self.subject.courses.add(self.course)

    def _valid_entry(self, **overrides):
        defaults = dict(
            staff=self.staff, session=self.session, course=self.course,
            subject=self.subject, room=self.room, start_datetime=_next_monday_9am(),
            duration_minutes=60,
        )
        defaults.update(overrides)
        return ExtraClassSchedule(**defaults)

    def test_valid_schedule_passes(self):
        self._valid_entry().full_clean()

    def test_missing_start_datetime_rejected(self):
        entry = self._valid_entry()
        entry.start_datetime = None
        with self.assertRaises(ValidationError):
            entry.clean()

    def test_non_positive_duration_rejected(self):
        with self.assertRaises(ValidationError):
            self._valid_entry(duration_minutes=0).clean()

    def test_subject_not_taught_by_staff_rejected(self):
        with self.assertRaises(ValidationError):
            self._valid_entry(staff=self.other_staff).clean()

    def test_subject_not_in_course_rejected(self):
        with self.assertRaises(ValidationError):
            self._valid_entry(course=self.other_course).clean()

    def test_teacher_double_booking_rejected(self):
        # Regression test: this clean() used to wrap its conflict checks in
        # a bare `except Exception: pass`, which silently swallowed the
        # ValidationError raised below (ValidationError is an Exception) --
        # every conflict check in this method was a no-op. Fixed to only
        # swallow genuine datetime-mapping errors, not the deliberate
        # ValidationErrors that are the entire point of this block.
        start = _next_monday_9am()
        TimetableEntry.objects.create(
            session=self.session, course=self.course, section=None,
            subject=self.subject, staff=self.staff, room=self.room,
            day="Mon", period_number=1, duration_periods=1,
        )
        with self.assertRaises(ValidationError) as ctx:
            self._valid_entry(start_datetime=start).clean()
        self.assertIn("another class", str(ctx.exception))

    def test_room_double_booking_rejected(self):
        # Different staff *and* different course from the entry under test,
        # so only the room-clash check (not the staff/course ones) can fire.
        start = _next_monday_9am()
        other_subject = Subject.objects.create(name="Networks", staff=self.other_staff, credits=1)
        other_subject.courses.add(self.other_course)
        TimetableEntry.objects.create(
            session=self.session, course=self.other_course, section=None,
            subject=other_subject, staff=self.other_staff, room=self.room,
            day="Mon", period_number=1, duration_periods=1,
        )
        with self.assertRaises(ValidationError) as ctx:
            self._valid_entry(start_datetime=start).clean()
        self.assertIn("Room is occupied", str(ctx.exception))

    def test_staff_unavailability_overlap_rejected(self):
        start = _next_monday_9am()
        StaffUnavailability.objects.create(
            staff=self.staff, session=self.session, day="Mon",
            period_number=1, duration_periods=1,
        )
        with self.assertRaises(ValidationError) as ctx:
            self._valid_entry(start_datetime=start).clean()
        self.assertIn("unavailability", str(ctx.exception))

    def test_unavailability_exception_date_lifts_the_block(self):
        # A one-time exception_date on the unavailability record means "not
        # unavailable on this specific date" -- clean() should allow it.
        start = _next_monday_9am()
        StaffUnavailability.objects.create(
            staff=self.staff, session=self.session, day="Mon",
            period_number=1, duration_periods=1, exception_date=start.date(),
        )
        self._valid_entry(start_datetime=start).clean()  # should not raise

    def test_no_conflict_different_room_and_time_passes(self):
        # Same staff/course, but a different day entirely -- must not
        # trigger the conflict checks above.
        TimetableEntry.objects.create(
            session=self.session, course=self.course, section=None,
            subject=self.subject, staff=self.staff, room=self.room,
            day="Tue", period_number=1, duration_periods=1,
        )
        self._valid_entry(start_datetime=_next_monday_9am()).full_clean()
