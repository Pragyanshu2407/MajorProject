import django_filters

from ..models import AttendanceReport, StudentResult


class AttendanceReportFilter(django_filters.FilterSet):
    subject = django_filters.NumberFilter(field_name='attendance__subject_id')
    date_from = django_filters.DateFilter(field_name='attendance__date', lookup_expr='gte')
    date_to = django_filters.DateFilter(field_name='attendance__date', lookup_expr='lte')

    class Meta:
        model = AttendanceReport
        fields = ['subject', 'date_from', 'date_to']


class StudentResultFilter(django_filters.FilterSet):
    subject = django_filters.NumberFilter(field_name='subject_id')

    class Meta:
        model = StudentResult
        fields = ['subject']
