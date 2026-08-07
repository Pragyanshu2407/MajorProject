from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import (
    AttendanceReport,
    LeaveReportStaff,
    LeaveReportStudent,
    NotificationStaff,
    NotificationStudent,
    StudentResult,
    TimetableEntry,
)
from .filters import AttendanceReportFilter, StudentResultFilter
from .serializers import (
    AttendanceReportSerializer,
    FCMTokenSerializer,
    LeaveCreateSerializer,
    LeaveSerializer,
    NotificationSerializer,
    ProfileSerializer,
    StudentResultSerializer,
    TimetableEntrySerializer,
)

# user_type codes from CustomUser.USER_TYPE -- kept as constants here since
# the API layer branches on role in several places.
USER_TYPE_HOD = '1'
USER_TYPE_STAFF = '2'
USER_TYPE_STUDENT = '3'


class MeView(APIView):
    """GET /me/ -- the authenticated user's profile. Shape depends on role:
    a student gets course/section/semester, staff gets course, admin gets
    neither. No ID is ever accepted from the client -- this is always
    "your own" profile, by construction.
    """

    def get(self, request, *args, **kwargs):
        user = request.user
        data = {
            'id': user.id,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'gender': user.gender,
            'profile_pic': str(user.profile_pic),
            'role': 'admin',
            'course': None,
            'section': None,
            'semester': None,
        }
        if user.user_type == USER_TYPE_STUDENT:
            student = user.student
            data.update({
                'role': 'student',
                'course': student.course.name if student.course else None,
                'section': student.section.name if student.section else None,
                'semester': str(student.semester.number) if student.semester else None,
            })
        elif user.user_type == USER_TYPE_STAFF:
            staff = user.staff
            data.update({
                'role': 'staff',
                'course': staff.course.name if staff.course else None,
            })
        serializer = ProfileSerializer(data)
        return Response(serializer.data)


class MyAttendanceView(generics.ListAPIView):
    """GET /attendance/ -- the authenticated student's own attendance
    records. Empty for non-students (attendance is a student-only concept
    in this app) rather than erroring, so a mixed-role client doesn't need
    special-case handling for a 403.
    """
    serializer_class = AttendanceReportSerializer
    filterset_class = AttendanceReportFilter

    def get_queryset(self):
        user = self.request.user
        if user.user_type != USER_TYPE_STUDENT:
            return AttendanceReport.objects.none()
        return (
            AttendanceReport.objects.filter(student=user.student)
            .select_related('attendance', 'attendance__subject')
            .order_by('-attendance__date')
        )


class MyResultsView(generics.ListAPIView):
    """GET /results/ -- the authenticated student's own exam results."""
    serializer_class = StudentResultSerializer
    filterset_class = StudentResultFilter

    def get_queryset(self):
        user = self.request.user
        if user.user_type != USER_TYPE_STUDENT:
            return StudentResult.objects.none()
        return (
            StudentResult.objects.filter(student=user.student)
            .select_related('subject')
            .order_by('subject__name')
        )


class MyNotificationsView(generics.ListAPIView):
    """GET /notifications/ -- the authenticated user's own in-app
    notifications (student or staff inbox, depending on role)."""
    serializer_class = NotificationSerializer

    def get_queryset(self):
        user = self.request.user
        if user.user_type == USER_TYPE_STUDENT:
            return NotificationStudent.objects.filter(student=user.student).order_by('-created_at')
        if user.user_type == USER_TYPE_STAFF:
            return NotificationStaff.objects.filter(staff=user.staff).order_by('-created_at')
        return NotificationStudent.objects.none()


class MyTimetableView(generics.ListAPIView):
    """GET /timetable/ -- a student's own section timetable, or a staff
    member's own teaching timetable."""
    serializer_class = TimetableEntrySerializer

    def get_queryset(self):
        user = self.request.user
        base = TimetableEntry.objects.select_related('subject', 'staff__admin', 'room')
        if user.user_type == USER_TYPE_STUDENT:
            student = user.student
            return base.filter(session=student.session, section=student.section).order_by('day', 'period_number')
        if user.user_type == USER_TYPE_STAFF:
            return base.filter(staff=user.staff).order_by('day', 'period_number')
        return TimetableEntry.objects.none()


class MyLeaveView(generics.ListAPIView):
    """GET /leave/ -- own leave application history.
    POST /leave/ -- submit a new leave application (student or staff, based
    on the authenticated user's role -- there's no "on behalf of" option).
    """
    serializer_class = LeaveSerializer

    def get_queryset(self):
        user = self.request.user
        if user.user_type == USER_TYPE_STUDENT:
            return LeaveReportStudent.objects.filter(student=user.student).order_by('-created_at')
        if user.user_type == USER_TYPE_STAFF:
            return LeaveReportStaff.objects.filter(staff=user.staff).order_by('-created_at')
        return LeaveReportStudent.objects.none()

    def post(self, request, *args, **kwargs):
        write_serializer = LeaveCreateSerializer(data=request.data)
        write_serializer.is_valid(raise_exception=True)
        user = request.user
        if user.user_type == USER_TYPE_STUDENT:
            obj = LeaveReportStudent.objects.create(student=user.student, **write_serializer.validated_data)
        elif user.user_type == USER_TYPE_STAFF:
            obj = LeaveReportStaff.objects.create(staff=user.staff, **write_serializer.validated_data)
        else:
            raise PermissionDenied("Only students and staff can submit leave applications.")
        return Response(LeaveSerializer(obj).data, status=status.HTTP_201_CREATED)


class FCMTokenView(APIView):
    """POST /fcm-token/ -- register/update the authenticated user's device
    token for push notifications. Always updates the caller's own account;
    no user ID is ever accepted from the request body.
    """

    def post(self, request, *args, **kwargs):
        serializer = FCMTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request.user.fcm_token = serializer.validated_data['token']
        request.user.save(update_fields=['fcm_token'])
        return Response({'status': 'ok'})
