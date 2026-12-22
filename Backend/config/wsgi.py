"""WSGI config for WiseInvestor project."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

application = get_wsgi_application()

# Non-runserver processes and autoreloader supervisors do not start this.
from apps.recommendations.v55.scheduler import start_local_scheduler

start_local_scheduler()
