from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    """Custom User model — login bằng email thay vì username."""

    email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=20, blank=True, default='')
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)

    LANGUAGE_CHOICES = [
        ('vi', 'Vietnamese'),
        ('cn', 'Chinese Simplified'),
        ('tw', 'Chinese Traditional'),
        ('en', 'English'),
    ]
    preferred_language = models.CharField(max_length=5, choices=LANGUAGE_CHOICES, default='vi')
    preferred_currency = models.CharField(max_length=3, default='VND')
    email_verified_at = models.DateTimeField(null=True, blank=True)

    # Security settings
    is_2fa_enabled = models.BooleanField(default=False)
    is_sms_enabled = models.BooleanField(default=False)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    class Meta:
        db_table = 'accounts_user'
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return self.email


class OTPCode(models.Model):
    PURPOSE_CHOICES = [
        ('2fa_enable', 'Enable 2FA'),
        ('2fa_disable', 'Disable 2FA'),
        ('login_verify', 'Login Verification'),
        ('password_reset', 'Password Reset'),
        ('email_verify', 'Email Verification'),
        ('password_change', 'Password Change'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='otp_codes')
    code = models.CharField(max_length=6)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    attempts = models.IntegerField(default=0)

    class Meta:
        db_table = 'accounts_otp'
        ordering = ['-created_at']

    def is_expired(self):
        return timezone.now() > self.expires_at

    def is_valid(self):
        return not self.is_used and not self.is_expired() and self.attempts < 5

    def __str__(self):
        # Never include the raw code — admin titles, logs, and history use __str__.
        return f"OTP #{self.pk} for {self.user.email} ({self.purpose})"


class SocialAccount(models.Model):
    """External identity link (OIDC/OAuth provider -> local user)."""

    PROVIDER_CHOICES = [
        ('google', 'Google'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='social_accounts')
    provider = models.CharField(max_length=50, choices=PROVIDER_CHOICES)
    provider_user_id = models.CharField(max_length=255)
    email = models.EmailField(blank=True, default='')
    raw_profile = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'accounts_social_account'
        unique_together = [('provider', 'provider_user_id')]
        indexes = [
            models.Index(fields=['provider', 'provider_user_id']),
            models.Index(fields=['user', 'provider']),
        ]

    def __str__(self):
        return f"{self.provider}:{self.provider_user_id} -> {self.user.email}"
