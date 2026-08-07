from django.urls import path
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views
from .serializers import TokenObtainPairSerializer

urlpatterns = [
    # AllowAny: these two must be reachable without already having a token
    # -- REST_FRAMEWORK's DEFAULT_PERMISSION_CLASSES (IsAuthenticated)
    # would otherwise apply here too, making it impossible to ever get a
    # first token. serializer_class=TokenObtainPairSerializer (our
    # subclass, not simplejwt's default) -- see that class for why.
    path('auth/token/', TokenObtainPairView.as_view(
        permission_classes=[AllowAny], serializer_class=TokenObtainPairSerializer,
    ), name='api_token_obtain'),
    path('auth/token/refresh/', TokenRefreshView.as_view(permission_classes=[AllowAny]), name='api_token_refresh'),
    path('me/', views.MeView.as_view(), name='api_me'),
    path('attendance/', views.MyAttendanceView.as_view(), name='api_attendance'),
    path('results/', views.MyResultsView.as_view(), name='api_results'),
    path('notifications/', views.MyNotificationsView.as_view(), name='api_notifications'),
    path('timetable/', views.MyTimetableView.as_view(), name='api_timetable'),
    path('leave/', views.MyLeaveView.as_view(), name='api_leave'),
    path('fcm-token/', views.FCMTokenView.as_view(), name='api_fcm_token'),
]
