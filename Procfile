# daphne (ASGI), not gunicorn (WSGI): WSGI servers can't handle the
# WebSocket upgrade the real-time notification feature needs. daphne serves
# regular HTTP through the same asgi.py app too, so this replaces gunicorn
# rather than running alongside it.
web: daphne -b 0.0.0.0 -p $PORT college_management_system.asgi:application
worker: python manage.py rqworker default
