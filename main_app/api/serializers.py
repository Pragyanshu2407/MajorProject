from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer as _BaseTokenObtainPairSerializer

from ..models import AttendanceReport, StudentResult, TimetableEntry


class TokenObtainPairSerializer(_BaseTokenObtainPairSerializer):
    """simplejwt's default validate() calls
    authenticate(request, **{self.username_field: ..., 'password': ...}),
    i.e. authenticate(request, email=..., password=...) for this project's
    USERNAME_FIELD. But EmailBackend.authenticate() (see main_app/EmailBackend.py)
    and django-axes (see the AXES_USERNAME_FORM_FIELD note in settings.py)
    both expect the credential under the literal "username" kwarg -- that's
    the convention doLogin() uses, and axes' lockout pre-check/failure-signal
    keying both depend on it matching. Called with "email" instead, both
    silently miss: EmailBackend's `username` param stays None (login always
    fails, even with correct credentials) and axes would track lockouts
    under a key its own pre-check never looks at, the exact bug fixed
    earlier for the web login flow. This swaps the key so the API login
    path uses the same convention as the rest of the app, rather than
    special-casing EmailBackend/axes to also accept "email".
    """

    def validate(self, attrs):
        attrs['username'] = attrs.pop(self.username_field)
        original_username_field = self.username_field
        self.username_field = 'username'
        try:
            return super().validate(attrs)
        finally:
            self.username_field = original_username_field


class ProfileSerializer(serializers.Serializer):
    """Role-aware "me" payload. A plain Serializer (not ModelSerializer)
    since the shape is assembled from CustomUser + Student/Staff/neither
    depending on role, not a single model."""
    id = serializers.IntegerField()
    email = serializers.EmailField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    gender = serializers.CharField()
    profile_pic = serializers.CharField()
    role = serializers.CharField()  # "student" | "staff" | "admin"
    course = serializers.CharField(allow_null=True)
    section = serializers.CharField(allow_null=True)
    semester = serializers.CharField(allow_null=True)


class AttendanceReportSerializer(serializers.ModelSerializer):
    subject = serializers.CharField(source='attendance.subject.name', read_only=True)
    date = serializers.DateField(source='attendance.date', read_only=True)

    class Meta:
        model = AttendanceReport
        fields = ['id', 'subject', 'date', 'status']


class StudentResultSerializer(serializers.ModelSerializer):
    subject = serializers.CharField(source='subject.name', read_only=True)

    class Meta:
        model = StudentResult
        fields = ['id', 'subject', 'test1', 'test2', 'quiz', 'experiential', 'see', 'updated_at']


class NotificationSerializer(serializers.Serializer):
    """Common read shape over NotificationStudent/NotificationStaff -- two
    separate models with an identical shape for API purposes."""
    id = serializers.IntegerField()
    message = serializers.CharField()
    created_at = serializers.DateTimeField()


class TimetableEntrySerializer(serializers.ModelSerializer):
    subject = serializers.CharField(source='subject.name', read_only=True)
    staff = serializers.CharField(source='staff.admin.get_full_name', read_only=True)
    room = serializers.CharField(source='room.name', read_only=True)

    class Meta:
        model = TimetableEntry
        fields = ['id', 'day', 'period_number', 'duration_periods', 'is_lab', 'subject', 'staff', 'room']


class LeaveSerializer(serializers.Serializer):
    """Common read shape over LeaveReportStudent/LeaveReportStaff."""
    id = serializers.IntegerField()
    date = serializers.CharField()
    message = serializers.CharField()
    status = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class LeaveCreateSerializer(serializers.Serializer):
    date = serializers.CharField(max_length=60)
    message = serializers.CharField()


class FCMTokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=4096, allow_blank=True)
