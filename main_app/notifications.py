"""Reusable notification service.

The rest of the app should create notifications through notify_student()/
notify_staff() rather than constructing NotificationStudent/NotificationStaff
rows directly -- these two functions are the single place that couples "save
the in-app notification" to "push it to the user's device", with retry and
error handling already wired in. Callers don't need to know anything about
FCM, background queuing, or retries.
"""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.templatetags.static import static
from django.urls import reverse
from rq import Retry

from . import tasks
from .consumers import notification_group_for_user
from .models import NotificationStaff, NotificationStudent

NOTIFICATION_TITLE = "Student Management System"

# 3 attempts total, with increasing backoff -- covers a brief FCM/network
# blip without hammering it, without holding a job open indefinitely.
FCM_RETRY = Retry(max=3, interval=[10, 30, 90])


def _broadcast_to_websocket(user_id, notification, title):
    """Push straight to any open WebSocket connection for this user, if
    any -- this is what makes it "real-time" rather than "next page load".
    Cheap (one Redis PUBLISH via the channel layer), so unlike the FCM push
    this runs synchronously in the request, not through the job queue.
    """
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    async_to_sync(channel_layer.group_send)(
        notification_group_for_user(user_id),
        {
            "type": "notification.message",
            "data": {
                "id": notification.id,
                "title": title,
                "message": notification.message,
                "created_at": notification.created_at.isoformat(),
            },
        },
    )


def notify_student(student, message, title=NOTIFICATION_TITLE):
    """Record an in-app notification for `student` and deliver it two ways:
    instantly over WebSocket if they have a tab open, and as an FCM push to
    their device (backgrounded, with retry) either way. Returns the created
    NotificationStudent.
    """
    notification = NotificationStudent.objects.create(student=student, message=message)
    _broadcast_to_websocket(student.admin_id, notification, title)
    tasks.enqueue_or_run(
        tasks.send_fcm_push,
        retry=FCM_RETRY,
        token=student.admin.fcm_token,
        title=title,
        body=message,
        click_action=reverse('student_view_notification'),
        icon=static('dist/img/AdminLTELogo.png'),
    )
    return notification


def notify_staff(staff, message, title=NOTIFICATION_TITLE):
    """Record an in-app notification for `staff` and deliver it two ways:
    instantly over WebSocket if they have a tab open, and as an FCM push to
    their device (backgrounded, with retry) either way. Returns the created
    NotificationStaff.
    """
    notification = NotificationStaff.objects.create(staff=staff, message=message)
    _broadcast_to_websocket(staff.admin_id, notification, title)
    tasks.enqueue_or_run(
        tasks.send_fcm_push,
        retry=FCM_RETRY,
        token=staff.admin.fcm_token,
        title=title,
        body=message,
        click_action=reverse('staff_view_notification'),
        icon=static('dist/img/AdminLTELogo.png'),
    )
    return notification
