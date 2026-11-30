"""UserProfile model storing personal preferences and risk profile."""
from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    class RiskProfile(models.TextChoices):
        LOW = "LOW", "Conservative / Low"
        MODERATE = "MODERATE", "Moderate"
        HIGH = "HIGH", "Aggressive / High"

    class InvestmentExperience(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner (< 1 year)"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate (1 - 3 years)"
        EXPERT = "EXPERT", "Experienced (3+ years)"

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    date_of_birth = models.DateField(null=True, blank=True)
    profile_photo = models.ImageField(
        upload_to="profiles/", null=True, blank=True
    )
    address = models.TextField(blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    state = models.CharField(max_length=100, blank=True, default="")
    pincode = models.CharField(max_length=12, blank=True, default="")
    risk_profile = models.CharField(
        max_length=20,
        choices=RiskProfile.choices,
        default=RiskProfile.MODERATE,
    )
    preferred_language = models.CharField(max_length=16, default="en")
    investment_experience = models.CharField(
        max_length=20,
        choices=InvestmentExperience.choices,
        default=InvestmentExperience.BEGINNER,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_profiles"

    def __str__(self) -> str:
        return f"Profile<{self.user.email}>"
