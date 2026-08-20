import os
import random
import string
from datetime import timedelta

import resend
from django.utils import timezone

from .models import OTPCode
from .translations import custom_gettext_lazy as _

resend.api_key = os.getenv('RESEND_API_KEY', '')
FROM_EMAIL = os.getenv('RESEND_FROM_EMAIL', 'onboarding@resend.dev')


def generate_otp(user, purpose):
    """Generate a 6-digit OTP, invalidate old ones for same purpose, save to DB."""
    # Invalidate existing unused OTPs for same user+purpose
    OTPCode.objects.filter(
        user=user, purpose=purpose, is_used=False
    ).update(is_used=True)

    code = ''.join(random.choices(string.digits, k=6))
    otp = OTPCode.objects.create(
        user=user,
        code=code,
        purpose=purpose,
        expires_at=timezone.now() + timedelta(minutes=5),
    )
    return otp


def can_send_otp(user, purpose):
    """Rate limit: 1 OTP per 60 seconds per user+purpose."""
    recent = OTPCode.objects.filter(
        user=user,
        purpose=purpose,
        created_at__gte=timezone.now() - timedelta(seconds=60),
    ).exists()
    return not recent


def verify_otp(user, code, purpose):
    """Verify OTP code. Returns (success, error_message)."""
    otp = OTPCode.objects.filter(
        user=user, purpose=purpose, is_used=False
    ).order_by('-created_at').first()

    if not otp:
        return False, _('Không tìm thấy mã OTP. Vui lòng yêu cầu mã mới.')

    if otp.is_expired():
        return False, _('Mã OTP đã hết hạn. Vui lòng yêu cầu mã mới.')

    if otp.attempts >= 5:
        otp.is_used = True
        otp.save(update_fields=['is_used'])
        return False, _('Đã nhập sai quá nhiều lần. Vui lòng yêu cầu mã mới.')

    if otp.code != code:
        otp.attempts += 1
        otp.save(update_fields=['attempts'])
        remaining = 5 - otp.attempts
        return False, _('Mã OTP không đúng. Còn %(remaining)d lần thử.') % {'remaining': remaining}

    # Mark as used
    otp.is_used = True
    otp.save(update_fields=['is_used'])
    return True, None


def send_otp_email(email, code, purpose):
    """Send OTP email via Resend with nice HTML template."""
    purpose_labels = {
        '2fa_enable': 'bật xác thực 2 bước',
        '2fa_disable': 'tắt xác thực 2 bước',
        'login_verify': 'đăng nhập',
        'password_reset': 'đặt lại mật khẩu',
        'email_verify': 'xác thực email',
        'password_change': 'đổi mật khẩu',
    }
    label = purpose_labels.get(purpose, 'xác thực')

    html = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 480px; margin: 0 auto; padding: 32px; background: #0f172a; border-radius: 16px; color: #e2e8f0;">
        <div style="text-align: center; margin-bottom: 24px;">
            <h1 style="color: #38bdf8; font-size: 24px; margin: 0;">越股小潘</h1>
            <p style="color: #94a3b8; font-size: 14px; margin-top: 4px;">Mã xác thực OTP</p>
        </div>
        <div style="text-align: center; padding: 24px; background: #1e293b; border-radius: 12px; margin-bottom: 24px;">
            <p style="color: #94a3b8; font-size: 14px; margin: 0 0 12px 0;">Mã OTP để <strong style="color: #e2e8f0;">{label}</strong>:</p>
            <div style="font-size: 36px; font-weight: bold; letter-spacing: 8px; color: #38bdf8; padding: 12px 0;">{code}</div>
            <p style="color: #64748b; font-size: 12px; margin: 12px 0 0 0;">Mã có hiệu lực trong 5 phút</p>
        </div>
        <p style="color: #64748b; font-size: 12px; text-align: center; margin: 0;">
            Nếu bạn không yêu cầu mã này, vui lòng bỏ qua email này.
        </p>
    </div>
    """

    resend.Emails.send({
        'from': FROM_EMAIL,
        'to': [email],
        'subject': f'越股小潘 — Mã OTP: {code}',
        'html': html,
    })
