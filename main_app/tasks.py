import json
import logging

import django_rq
import requests
from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.message import EmailMultiAlternatives
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

FCM_SEND_URL = "https://fcm.googleapis.com/fcm/send"

# Token states FCM reports that mean the token itself is dead -- retrying
# won't help, and the stored token should stop being used.
_FCM_DEAD_TOKEN_ERRORS = {'NotRegistered', 'InvalidRegistration'}


class FCMDeliveryError(Exception):
    """Raised for FCM failures worth retrying (network/server errors).
    Deliberately not raised for permanent failures (missing config, no
    token, FCM reporting the token is dead) -- see send_fcm_push."""


def enqueue_or_run(func, *args, retry=None, **kwargs):
    """Queue a job for a background worker; run it inline if Redis/the
    worker isn't reachable (e.g. local dev with no Redis running), so the
    feature degrades to its old synchronous behavior instead of breaking.

    `retry` (an rq.Retry) only applies to the queued path -- there's no
    meaningful way to do backoff-and-retry synchronously inside a request,
    so the inline fallback just runs the job once and logs (not raises) on
    failure, same as any other best-effort inline call.
    """
    try:
        django_rq.enqueue(func, *args, retry=retry, **kwargs)
    except RedisError:
        logger.warning("Redis unavailable, running %s inline instead of queuing", func.__name__)
        try:
            func(*args, **kwargs)
        except Exception:
            logger.exception("%s failed running inline (no retry available without a worker)", func.__name__)


def _clear_dead_fcm_token(token):
    from .models import CustomUser  # local import: avoid a settings->tasks->models import cycle
    updated = CustomUser.objects.filter(fcm_token=token).update(fcm_token="")
    if updated:
        logger.info("Cleared dead FCM token from %d user(s)", updated)


def send_fcm_push(token, title, body, click_action, icon):
    """Push a single FCM notification. Runs in a background worker.

    Raises FCMDeliveryError for transient failures (network errors, FCM 5xx)
    so RQ's retry handling (see notifications.py) can retry with backoff.
    Does NOT raise for permanent failures (missing config, no token, FCM
    reporting the token itself is dead) -- retrying those would just waste
    attempts, so those cases log and return instead.
    """
    if not token:
        logger.info("No FCM token registered; skipping push notification")
        return
    server_key = settings.FCM_SERVER_KEY
    if not server_key:
        logger.warning("FCM_SERVER_KEY not configured; skipping push notification")
        return
    payload = {
        'notification': {
            'title': title,
            'body': body,
            'click_action': click_action,
            'icon': icon,
        },
        'to': token,
    }
    headers = {
        'Authorization': 'key=%s' % server_key,
        'Content-Type': 'application/json',
    }
    try:
        response = requests.post(FCM_SEND_URL, data=json.dumps(payload), headers=headers, timeout=10)
    except requests.RequestException as exc:
        logger.warning("FCM push failed (network error), will retry if attempts remain: %s", exc)
        raise FCMDeliveryError(str(exc)) from exc

    if response.status_code >= 500:
        logger.warning("FCM push failed (server error %s), will retry if attempts remain: %s",
                        response.status_code, response.text)
        raise FCMDeliveryError("FCM returned %s" % response.status_code)

    if response.status_code != 200:
        # e.g. 400 bad request, 401/403 bad server key -- retrying the exact
        # same request won't produce a different result.
        logger.error("FCM push failed permanently (status %s): %s", response.status_code, response.text)
        return

    result = response.json()
    if result.get('failure'):
        error_detail = (result.get('results') or [{}])[0].get('error')
        logger.warning("FCM push not delivered (token error: %s)", error_detail)
        if error_detail in _FCM_DEAD_TOKEN_ERRORS:
            _clear_dead_fcm_token(token)
    else:
        logger.info("FCM push delivered")


def send_queued_email(subject, body, from_email, to, html_body=None):
    """Send one email via real SMTP. Runs in a background worker.

    Uses the smtp backend explicitly (not settings.EMAIL_BACKEND) since that
    setting points at AsyncEmailBackend, which enqueues this very function --
    using it here would enqueue forever instead of ever actually sending.
    """
    connection = get_connection(backend='main_app.email_backend.CompatibleSMTPBackend')
    message = EmailMultiAlternatives(
        subject=subject, body=body, from_email=from_email, to=to, connection=connection,
    )
    if html_body:
        message.attach_alternative(html_body, "text/html")
    try:
        message.send()
    except Exception:
        logger.exception("Background email send failed (to=%s)", to)
