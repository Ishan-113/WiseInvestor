from django.db.models import Q
from django.utils import timezone

from apps.configuration.models import RiskDisclosure
from apps.information.models import (
    InformationFAQ,
    InformationPage,
    PublicationStatus,
    PublicAnnouncement,
)


def public_information_pages():
    return InformationPage.objects.filter(
        status=PublicationStatus.PUBLISHED,
        is_current=True,
        published_at__lte=timezone.now(),
    )


def public_faqs():
    return InformationFAQ.objects.filter(
        status=PublicationStatus.PUBLISHED,
        published_at__lte=timezone.now(),
    )


def public_announcements():
    now = timezone.now()
    return PublicAnnouncement.objects.filter(
        status=PublicationStatus.PUBLISHED,
        published_at__lte=now,
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))


def public_risk_disclosures():
    return RiskDisclosure.objects.filter(
        organization__isnull=True,
        is_active=True,
        effective_from__lte=timezone.localdate(),
    ).order_by("-effective_from", "-id")
