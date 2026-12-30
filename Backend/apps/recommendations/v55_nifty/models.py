from django.conf import settings
from django.db import models


class NiftyPaperSession(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    analyst = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    active = models.BooleanField(default=True)
    state = models.JSONField(default=dict)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("organization", "day"), name="v55_nifty_org_day"),
        ]
