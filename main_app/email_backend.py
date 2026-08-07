from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.smtp import EmailBackend as DjangoSMTPBackend
from django.core.mail.utils import DNS_NAME


class CompatibleSMTPBackend(DjangoSMTPBackend):
    """Django 3.1's SMTP backend unconditionally calls
    ``connection.starttls(keyfile=self.ssl_keyfile, certfile=self.ssl_certfile)``.
    Python 3.12+ removed the keyfile/certfile parameters from
    smtplib.SMTP.starttls() (in favor of an ssl.SSLContext), so that call now
    raises ``TypeError: SMTP.starttls() got an unexpected keyword argument
    'keyfile'`` -- breaking all outgoing email, independent of anything else
    in this file. This override only omits those arguments when they're
    unset (the common case, including this project's config); behavior is
    otherwise identical to Django's own implementation.
    """

    def open(self):
        if self.connection:
            return False
        connection_params = {'local_hostname': DNS_NAME.get_fqdn()}
        if self.timeout is not None:
            connection_params['timeout'] = self.timeout
        if self.use_ssl:
            connection_params.update({'keyfile': self.ssl_keyfile, 'certfile': self.ssl_certfile})
        try:
            self.connection = self.connection_class(self.host, self.port, **connection_params)
            if not self.use_ssl and self.use_tls:
                if self.ssl_keyfile or self.ssl_certfile:
                    self.connection.starttls(keyfile=self.ssl_keyfile, certfile=self.ssl_certfile)
                else:
                    self.connection.starttls()
            if self.username and self.password:
                self.connection.login(self.username, self.password)
            return True
        except OSError:
            if not self.fail_silently:
                raise


class AsyncEmailBackend(BaseEmailBackend):
    """Queues outgoing email to a background worker instead of blocking the
    request on an SMTP round-trip. Used for everything that calls Django's
    normal mail API (send_mail, EmailMessage.send, and Django's built-in
    password-reset flow), with no call-site changes needed.
    """

    def send_messages(self, email_messages):
        # Imported here, not at module scope, to avoid a settings.py -> tasks.py
        # -> django_rq -> settings.py import cycle at Django startup.
        from .tasks import enqueue_or_run, send_queued_email

        sent = 0
        for message in email_messages:
            html_body = None
            for content, mimetype in getattr(message, 'alternatives', []) or []:
                if mimetype == 'text/html':
                    html_body = content
                    break
            enqueue_or_run(
                send_queued_email,
                subject=message.subject,
                body=message.body,
                from_email=message.from_email,
                to=list(message.to),
                html_body=html_body,
            )
            sent += 1
        return sent
