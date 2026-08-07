"""EmailBackend + doLogin() + django-axes lockout behavior.

These pin down two bugs that were fixed earlier in this codebase's history:
1. EmailBackend.authenticate() used to be missing the `request` parameter
   Django's standard authenticate() dispatcher requires, which made every
   backend silently unbindable via that path (only worked because doLogin
   called EmailBackend directly, bypassing the dispatcher).
2. AXES_USERNAME_FORM_FIELD once got set to "email" to "match the form
   field name", which desynced axes' lockout pre-check from its
   failure-recording signal (they use different code paths to extract the
   username) -- failures got filed under a key the pre-check never looked
   at, so a locked-out account could still log in with the correct
   password on the very next attempt. Left at its default ("username",
   matching the kwarg name doLogin/EmailBackend actually use).
"""
from django.contrib.auth import authenticate, get_user
from django.test import RequestFactory, override_settings

from main_app.tests.base import MediaIsolatedTestCase
from main_app.tests.factories import create_staff_user


@override_settings(AXES_FAILURE_LIMIT=3, AXES_COOLOFF_TIME=None)
class LoginLockoutTests(MediaIsolatedTestCase):
    def setUp(self):
        self.user = create_staff_user("locktest@example.com", password="CorrectHorse123")
        # AxesBackend requires a real request object (it raises rather than
        # treating a missing one as "not authenticated"), so build one the
        # same way the request/response cycle would -- unlike calling
        # authenticate() with no request at all, which errors before it
        # even gets to checking credentials.
        self.request = RequestFactory().post('/doLogin/')

    def test_authenticate_dispatcher_accepts_username_kwarg(self):
        # This is the exact call shape doLogin() uses -- if EmailBackend's
        # signature is wrong, Django's authenticate() dispatcher silently
        # skips it (bind() fails) and this returns None even for correct
        # credentials.
        user = authenticate(self.request, username="locktest@example.com", password="CorrectHorse123")
        self.assertIsNotNone(user)
        self.assertEqual(user.pk, self.user.pk)

    def test_wrong_password_does_not_authenticate(self):
        user = authenticate(self.request, username="locktest@example.com", password="wrong")
        self.assertIsNone(user)

    def test_lockout_after_failure_limit_blocks_even_correct_password(self):
        for _ in range(3):
            resp = self.client.post('/doLogin/', {
                'email': 'locktest@example.com', 'password': 'wrong',
            })
        # The 3rd failure should already be locked out (403), and critically,
        # a subsequent attempt with the *correct* password must also be
        # blocked -- not silently let through, which was the bug.
        resp = self.client.post('/doLogin/', {
            'email': 'locktest@example.com', 'password': 'CorrectHorse123',
        })
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(get_user(self.client).is_authenticated)

    def test_different_account_same_ip_is_not_collaterally_locked(self):
        other = create_staff_user("otheraccount@example.com", password="OtherPass123")
        for _ in range(3):
            self.client.post('/doLogin/', {'email': 'locktest@example.com', 'password': 'wrong'})

        resp = self.client.post('/doLogin/', {
            'email': 'otheraccount@example.com', 'password': 'OtherPass123',
        })
        self.assertEqual(resp.status_code, 302)  # normal redirect on success
        self.assertTrue(get_user(self.client).is_authenticated)

    def test_axes_tracks_the_real_username_not_none(self):
        from axes.models import AccessAttempt
        self.client.post('/doLogin/', {'email': 'locktest@example.com', 'password': 'wrong'})
        attempts = list(AccessAttempt.objects.all())
        self.assertTrue(attempts)
        self.assertTrue(
            any(a.username == 'locktest@example.com' for a in attempts),
            "failed attempts must be keyed by the real email, not None -- "
            "see AXES_USERNAME_FORM_FIELD note in settings.py",
        )
